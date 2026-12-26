# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import connection, connections, transaction
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework.test import APIClient

from accounts.models import User
from conftest import TEST_PASSWORD
from curriculum.models import Assessment, AssignmentSubmission, Course, Module, Node, StudentNodeProgress, NEEDS_MANUAL_REVIEW
from curriculum.tasks import auto_evaluate_submission
from gamification.models import NodeCompletionReward
from organizations.models import Organization, OrganizationMember, Batch, BatchStudent
from rbac.models import Role


@pytest.fixture
def learner():
    org = Organization.objects.create(name='Grading Org', contact_email='grading@example.com')
    student = User.objects.create_user(email='student-grading@example.com', password=TEST_PASSWORD)
    role, _ = Role.objects.get_or_create(name='student')
    member = OrganizationMember.objects.create(organization=org, user=student, role=role)
    course = Course.objects.create(organization=org, title='Grading Course', status='Published')
    module = Module.objects.create(course=course, title='Module')
    node = Node.objects.create(module=module, title='Assignment')
    assessment = Assessment.objects.create(
        node=node, prompt='Question', assignment_type='MCQ',
        expected_answer_schema={'correct_option_id': 1, 'points': 10},
        passing_score_percentage=50, max_attempts=1,
    )
    today = timezone.localdate()
    batch = Batch.objects.create(organization=org, name='Batch', start_date=today - timedelta(days=1), end_date=today + timedelta(days=1))
    batch.courses.add(course)
    BatchStudent.objects.create(batch=batch, student=member, course=course)
    return member, assessment


def _submit(member, assessment, payload):
    client = APIClient()
    client.force_authenticate(user=member.user)
    return client.post(reverse('assignment-submission', args=[assessment.node_id]), {'payload': payload}, format='json')


@pytest.mark.django_db(transaction=True)
def test_submit_dispatches_after_commit_and_grades_once(learner):
    member, assessment = learner

    def grade(submission_id):
        assert not connection.in_atomic_block
        assert AssignmentSubmission.objects.get(pk=submission_id).status == 'Pending'
        auto_evaluate_submission(submission_id)

    with patch('curriculum.tasks.auto_evaluate_submission.delay', side_effect=grade) as dispatch:
        with transaction.atomic():
            response = _submit(member, assessment, {'selected_option_id': '1'})
            assert response.status_code == 202
            assert AssignmentSubmission.objects.get().status == 'Pending'
            dispatch.assert_not_called()
        submission = AssignmentSubmission.objects.get()
        dispatch.assert_called_once_with(submission.pk)
    assert submission.status == 'Graded'
    assert submission.awarded_score == 100
    assert StudentNodeProgress.objects.get(student=member, node=assessment.node).status == 'Completed'
    graded_at = submission.graded_at
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.graded_at == graded_at
    assert NodeCompletionReward.objects.filter(organization_member=member, node=assessment.node).count() == 1


@pytest.mark.django_db(transaction=True)
def test_rollback_does_not_publish(learner):
    member, assessment = learner
    with patch('curriculum.tasks.auto_evaluate_submission.delay') as dispatch:
        with transaction.atomic():
            assert _submit(member, assessment, {'selected_option_id': 1}).status_code == 202
            transaction.set_rollback(True)
        dispatch.assert_not_called()
    assert not AssignmentSubmission.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_broker_failure_is_logged_and_recoverable(learner, caplog):
    member, assessment = learner
    with patch('curriculum.tasks.auto_evaluate_submission.delay', side_effect=OperationalError('broker unavailable')):
        response = _submit(member, assessment, {'selected_option_id': 1})
    assert response.status_code == 202
    submission = AssignmentSubmission.objects.get()
    assert submission.status == 'Pending'
    assert 'left Pending for recovery' in caplog.text
    call_command('recover_pending_assignments')
    submission.refresh_from_db()
    assert submission.status == 'Pending'  # Default minimum age avoids in-flight work.
    call_command('recover_pending_assignments', min_age_minutes=0, limit=1)
    submission.refresh_from_db()
    assert submission.status == 'Graded'
    assert submission.awarded_score == 100
    assert StudentNodeProgress.objects.get(student=member, node=assessment.node).status == 'Completed'


@pytest.mark.django_db
@pytest.mark.parametrize('assignment_type,schema,payload,threshold', [
    ('MCQ', {}, {}, 0),
    ('MCQ', {'correct_option_id': 1, 'points': 0}, {'selected_option_id': 1}, 50),
    ('MCQ', {'correct_option_id': True, 'points': 10}, {'selected_option_id': True}, 50),
    ('MCQ', {'correct_option_id': 1, 'points': 10}, {}, 0),
    ('MCQ', {'correct_option_id': 1, 'points': 10}, {'selected_option_id': None}, 0),
    ('MCQ', {'correct_option_id': 1, 'points': 10}, {'selected_option_id': {}}, 0),
    ('MCQ', {'correct_option_id': 1, 'points': 10}, 'not an object', 50),
    ('MCQ', {'correct_option_id': 1, 'points': 10}, {'selected_option_id': 1}, 101),
    ('Short Answer', {'required_keywords': [], 'points': 10}, {'answer_text': 'anything'}, 0),
    ('Short Answer', {'required_keywords': [''], 'points': 10}, {'answer_text': 'anything'}, 0),
    ('Short Answer', {'required_keywords': ['key', 123], 'points': 10}, {'answer_text': 'key'}, 0),
    ('Short Answer', {'required_keywords': ['key'], 'points': 10}, {'answer_text': ' '}, 0),
    ('Short Answer', {'required_keywords': ['key'], 'points': 10}, {'answer_text': ['key']}, 0),
])
def test_invalid_or_missing_data_requires_manual_review(learner, assignment_type, schema, payload, threshold):
    member, assessment = learner
    assessment.assignment_type = assignment_type
    assessment.expected_answer_schema = schema
    assessment.passing_score_percentage = threshold
    assessment.save()
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member, payload=payload)
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.status == NEEDS_MANUAL_REVIEW
    assert submission.awarded_score is None
    assert submission.graded_at is None
    assert not StudentNodeProgress.objects.filter(student=member, node=assessment.node, status='Completed').exists()


@pytest.mark.django_db
@pytest.mark.parametrize('threshold,expected_completed', [(0, False), (1, False), (100, False)])
def test_valid_wrong_answer_respects_percentage_threshold(learner, threshold, expected_completed):
    member, assessment = learner
    assessment.passing_score_percentage = threshold
    assessment.save(update_fields=['passing_score_percentage'])
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member, payload={'selected_option_id': 2})
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.status == 'Graded'
    assert submission.awarded_score == 0
    assert StudentNodeProgress.objects.filter(student=member, node=assessment.node, status='Completed').exists() == expected_completed


@pytest.mark.django_db
def test_reconciliation_failure_rolls_back_grade(learner):
    member, assessment = learner
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member, payload={'selected_option_id': 1})
    with patch('curriculum.completion.reconcile_node_completion', side_effect=RuntimeError('test failure')):
        with pytest.raises(RuntimeError, match='test failure'):
            auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.status == 'Pending'
    assert submission.awarded_score is None
    assert not StudentNodeProgress.objects.exists()
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.status == 'Graded'
    assert submission.awarded_score == 100


@pytest.mark.django_db
def test_reject_non_object_without_consuming_attempt(learner):
    member, assessment = learner
    assert _submit(member, assessment, ['answer']).status_code == 400
    assert not AssignmentSubmission.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_submits_cannot_exceed_attempt_limit(learner):
    if not connection.features.has_select_for_update:
        pytest.skip('Requires database row locks.')
    member, assessment = learner
    # Load related identity before sharing with the worker threads.
    member.user
    barrier = Barrier(2)

    def attempt():
        try:
            barrier.wait(timeout=10)
            return _submit(member, assessment, {'selected_option_id': 1}).status_code
        finally:
            connections.close_all()

    with patch('curriculum.tasks.auto_evaluate_submission.delay') as dispatch:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.submit(attempt), executor.submit(attempt)
            assert sorted([first.result(timeout=30), second.result(timeout=30)]) == [202, 403]
        dispatch.assert_called_once()
    assert AssignmentSubmission.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize('disabled', ['membership', 'user', 'organization', 'archive', 'assessment'])
def test_delayed_grading_does_not_complete_ineligible_node(learner, disabled):
    member, assessment = learner
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member, payload={'selected_option_id': 1})
    if disabled == 'membership':
        member.is_active = False
        member.save(update_fields=['is_active'])
    elif disabled == 'user':
        member.user.is_active = False
        member.user.save(update_fields=['is_active'])
    elif disabled == 'organization':
        member.organization.is_active = False
        member.organization.save(update_fields=['is_active'])
    elif disabled == 'archive':
        course = assessment.node.module.course
        course.status = 'Archived'
        course.save(update_fields=['status'])
    elif disabled == 'assessment':
        assessment.delete()
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.status == 'Graded'
    assert submission.awarded_score == 100
    assert not StudentNodeProgress.objects.filter(student=member, node=assessment.node, status='Completed').exists()
    assert not NodeCompletionReward.objects.filter(organization_member=member, node=assessment.node).exists()


@pytest.mark.django_db
def test_historical_raw_score_is_not_converted_on_replay(learner):
    member, assessment = learner
    submission = AssignmentSubmission.objects.create(
        assessment=assessment, student=member, payload={'selected_option_id': 1},
        status='Graded', awarded_score=10,
    )
    auto_evaluate_submission(submission.pk)
    submission.refresh_from_db()
    assert submission.awarded_score == 10
    assert submission.status == 'Graded'
    assert not StudentNodeProgress.objects.exists()
