# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import User
from analytics.models import DailyOrgMetrics, DailyBatchMetrics
from analytics.tasks import calculate_daily_analytics
from curriculum.models import (
    Course, Module, Node, LearningMaterial, StudentNodeProgress,
    Assessment, AssignmentSubmission, Task, TaskSubmission, Quiz, QuizSubmission,
)
from gamification.models import Certificate
from organizations.models import Organization, OrganizationMember, Batch, BatchStudent
from rbac.models import Role

pytestmark = pytest.mark.django_db


def _organization(name):
    return Organization.objects.create(name=name, contact_email=f'{name.lower()}@example.com')


def _member(org, name, active=True, user_active=True):
    role, _ = Role.objects.get_or_create(name='student')
    user = User.objects.create(email=f'{name}@example.com', is_active=user_active)
    return OrganizationMember.objects.create(organization=org, user=user, role=role, is_active=active)


def _course(org, title, status='Published'):
    course = Course.objects.create(organization=org, title=title, status=status)
    return Module.objects.create(course=course, title='Module')


def _batch(org, name, *courses, **overrides):
    today = timezone.localdate()
    batch = Batch.objects.create(
        **dict(
            dict(organization=org, name=name, start_date=today, end_date=today + timedelta(days=30)),
            **overrides,
        )
    )
    batch.courses.add(*courses)
    return batch


def _node(module, title):
    return Node.objects.create(module=module, title=title)


def _learning_node(module, title):
    node = _node(module, title)
    LearningMaterial.objects.create(node=node, content_type='Link')
    return node


def _assignment(module, title):
    node = _node(module, title)
    return Assessment.objects.create(node=node, assignment_type='MCQ', prompt='Test')


def _enroll(batch, learner, **kwargs):
    return BatchStudent.objects.create(batch=batch, student=learner, **kwargs)


def _score(assessment, learner, value):
    return AssignmentSubmission.objects.create(
        assessment=assessment, student=learner, awarded_score=value, status='Graded', payload={},
    )


def test_org_snapshot_counts_assigned_pairs_including_unstarted_dedupes_and_counts_certificates():
    today = timezone.localdate()
    org = _organization('Snapshot')
    module = _course(org, 'Published')
    n1 = _learning_node(module, 'Started')
    _learning_node(module, 'Unstarted')
    _node(module, 'Content-free heading')
    removed = _learning_node(module, 'Removed content')
    removed.learning_material.delete()
    unassigned = _learning_node(_course(org, 'Unassigned'), 'Historical progress')
    draft = _learning_node(_course(org, 'Draft', status='Draft'), 'Draft content')
    batch = _batch(org, 'Batch', module.course, draft.module.course)
    duplicate = _batch(org, 'Also assigned', module.course)
    future = _batch(org, 'Future', module.course, start_date=today + timedelta(days=1))
    expired = _batch(org, 'Expired', module.course, start_date=today - timedelta(days=5), end_date=today - timedelta(days=1))
    student = _member(org, 'completed')
    unstarted = _member(org, 'never-started')
    inactive = _member(org, 'membership-inactive', active=False)
    account_inactive = _member(org, 'account-inactive', user_active=False)
    future_only = _member(org, 'future-only')
    expired_only = _member(org, 'expired-only')
    for learner in (student, unstarted, inactive, account_inactive):
        _enroll(batch, learner, course=module.course)
    _enroll(duplicate, student)
    _enroll(future, future_only)
    _enroll(expired, expired_only)
    # Seed persisted historical rows without invoking automatic reward/
    # certificate issuance, which is a separate feature from analytics.
    StudentNodeProgress.objects.bulk_create([
        StudentNodeProgress(student=learner, node=n1, status='Completed')
        for learner in (student, inactive, account_inactive, future_only, expired_only)
    ] + [
        StudentNodeProgress(student=student, node=node, status='Completed')
        for node in (removed, unassigned, draft)
    ])

    Certificate.objects.create(
        certificate_id='valid', student=student.user, course=module.course, organization=org,
    )
    deleted = Certificate.objects.create(
        certificate_id='deleted', student=unstarted.user, course=module.course, organization=org,
    )
    deleted.delete()
    other = _organization('Other')
    other_course = _course(other, 'Other course').course
    Certificate.objects.create(certificate_id='other', student=student.user, course=other_course, organization=other)

    calculate_daily_analytics()
    metrics = DailyOrgMetrics.objects.get(organization=org, date=today)
    assert metrics.total_active_users == 4
    assert metrics.total_inactive_users == 2
    assert metrics.total_certificates_issued == 1
    assert metrics.avg_course_completion_rate == pytest.approx(25.0)
    assert not DailyBatchMetrics.objects.filter(batch_id__in=[future.id, expired.id]).exists()
    assert not DailyOrgMetrics.objects.filter(organization=org, date=today - timedelta(days=1)).exists()

    StudentNodeProgress.objects.create(student=unstarted, node=n1, status='Completed')
    calculate_daily_analytics()
    metrics.refresh_from_db()
    assert metrics.avg_course_completion_rate == pytest.approx(50.0)
    assert DailyOrgMetrics.objects.filter(organization=org).count() == 1
    assert DailyBatchMetrics.objects.filter(batch=batch).count() == 1


def test_batch_metrics_scores_and_progress_only_from_active_assigned_pairs():
    org = _organization('Pairmetrics')
    module = _course(org, 'Assigned')
    assessment = _assignment(module, 'Graded')
    other = _assignment(_course(org, 'Other course'), 'Not assigned')
    batch = _batch(org, 'A', module.course)
    student1 = _member(org, 'batch-active')
    student2 = _member(org, 'batch-active2')
    inactive = _member(org, 'batch-inactive')
    _enroll(batch, student1)
    _enroll(batch, student2)
    _enroll(batch, inactive, is_active=False)

    _score(assessment, student1, 80)
    _score(assessment, student2, 40)
    _score(assessment, inactive, 0)
    _score(other, student1, 100)
    for member in (student1, student2, inactive):
        StudentNodeProgress.objects.create(student=member, node=assessment.node, status='In_Progress')
    StudentNodeProgress.objects.create(student=student1, node=other.node, status='In_Progress')

    calculate_daily_analytics()
    metrics = DailyBatchMetrics.objects.get(batch=batch, date=timezone.localdate())
    assert metrics.avg_assignment_score == pytest.approx(60.0)
    assert metrics.top_drop_off_node_id == assessment.node_id
    assert metrics.students_at_risk_count == 1


def test_batch_metrics_dont_share_orgwide_average_and_direct_course_is_included():
    org = _organization('Scoped')
    assessment = _assignment(_course(org, 'Course'), 'Graded')
    for name, score in (('A', 90), ('B', 30)):
        batch = _batch(org, name)
        learner = _member(org, f'scoped-{name.lower()}')
        _enroll(batch, learner, course=assessment.node.module.course)
        _score(assessment, learner, score)

    calculate_daily_analytics()
    expected = {'A': 90, 'B': 30}
    for metrics in DailyBatchMetrics.objects.filter(batch__organization=org):
        assert metrics.avg_assignment_score == pytest.approx(expected[metrics.batch.name])


def test_batch_metrics_include_task_quiz_valid_scores_and_stable_dropoff_tie():
    org = _organization('Mixed')
    module = _course(org, 'Course')
    batch = _batch(org, 'Mixed', module.course)
    task_student = _member(org, 'task')
    quiz_student = _member(org, 'quiz')
    _enroll(batch, task_student)
    _enroll(batch, quiz_student)
    task = Task.objects.create(node=_node(module, 'Task node'), title='Task')
    quiz = Quiz.objects.create(node=_node(module, 'Quiz node'), name='Quiz')
    TaskSubmission.objects.create(task=task, student=task_student, status='Approved', awarded_score=80)
    TaskSubmission.objects.create(task=task, student=task_student, status='Pending')
    TaskSubmission.objects.create(task=task, student=task_student, status='Approved', awarded_score=101)
    QuizSubmission.objects.create(quiz=quiz, student=quiz_student, score=20, status='Failed')
    StudentNodeProgress.objects.create(student=task_student, node=task.node, status='In_Progress')
    StudentNodeProgress.objects.create(student=quiz_student, node=quiz.node, status='In_Progress')

    calculate_daily_analytics()

    metrics = DailyBatchMetrics.objects.get(batch=batch, date=timezone.localdate())
    assert metrics.avg_assignment_score == pytest.approx(50.0)
    assert metrics.students_at_risk_count == 1
    assert metrics.top_drop_off_node_id == min(task.node_id, quiz.node_id)


def test_empty_snapshot_is_finite():
    org = _organization('Empty')
    batch = _batch(org, 'Unstarted')
    calculate_daily_analytics()
    assert DailyOrgMetrics.objects.get(organization=org).avg_course_completion_rate == 0.0
    metrics = DailyBatchMetrics.objects.get(batch=batch)
    assert metrics.avg_assignment_score == 0.0
    assert metrics.students_at_risk_count == 0
    assert metrics.top_drop_off_node_id is None


def test_snapshot_query_count_does_not_grow_with_students():
    def run_with_students(name, count):
        org = _organization(name)
        module = _course(org, 'Course')
        batch = _batch(org, 'Batch', module.course)
        quiz = Quiz.objects.create(node=_node(module, 'Quiz node'), name='Quiz')
        for i in range(count):
            member = _member(org, f'{name.lower()}{i}')
            _enroll(batch, member)
            QuizSubmission.objects.create(quiz=quiz, student=member, score=40, status='Failed')
        with CaptureQueriesContext(connection) as ctx:
            calculate_daily_analytics()
        Organization.objects.filter(id=org.id).update(is_active=False)
        return len(ctx.captured_queries), batch

    small_queries, _ = run_with_students('Small', 2)
    large_queries, large_batch = run_with_students('Large', 12)

    assert large_queries == small_queries
    assert DailyBatchMetrics.objects.get(batch=large_batch, date=timezone.localdate()).students_at_risk_count == 12
