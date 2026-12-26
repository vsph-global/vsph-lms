# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.db import IntegrityError, close_old_connections, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.completion import reconcile_node_completion
from curriculum.models import (
    Assessment, AssignmentSubmission, Course, LearningMaterial, Module, Node,
    Quiz, QuizAnswer, QuizOption, QuizQuestion, QuizSubmission, StudentNodeProgress,
    Task, TaskSubmission,
)
from curriculum.serializers import QuizSubmissionSerializer
from gamification.models import Certificate, GamificationProfile, NodeCompletionReward
from gamification.utils import get_or_create_course_certificate
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role


@pytest.fixture
def setup(db):
    org = Organization.objects.create(name="Completion Org")
    member = OrganizationMember.objects.create(
        organization=org,
        user=User.objects.create_user(email="learner@completion.test"),
        role=Role.objects.get_or_create(name="student")[0],
    )
    admin = User.objects.create_user(email="admin@completion.test")
    OrganizationMember.objects.create(
        organization=org, user=admin, role=Role.objects.get_or_create(name="org_admin")[0],
    )
    course = Course.objects.create(organization=org, title="Course", status="Published")
    module = Module.objects.create(course=course, title="Module")
    node = Node.objects.create(module=module, title="Node")
    batch = Batch.objects.create(
        organization=org, name="Batch", start_date=timezone.localdate() - timedelta(days=1),
        end_date=timezone.localdate() + timedelta(days=1),
    )
    batch.courses.add(course)
    BatchStudent.objects.create(batch=batch, student=member, course=course)
    student_client = APIClient()
    student_client.force_authenticate(member.user)
    admin_client = APIClient()
    admin_client.force_authenticate(admin)
    return member, course, node, student_client, admin_client


def make_quiz(node, name="Quiz"):
    quiz = Quiz.objects.create(node=node, name=name)
    question = QuizQuestion.objects.create(quiz=quiz, question_text="Pick correct")
    correct = QuizOption.objects.create(question=question, option_text="Correct", is_correct=True)
    wrong = QuizOption.objects.create(question=question, option_text="Wrong", is_correct=False)
    return quiz, question, correct, wrong


def submit_quiz(client, data, correct=True):
    quiz, question, right, wrong = data
    return client.post(
        reverse("quiz-submission", kwargs={"quiz_id": quiz.pk}),
        {"answers": [{"question": question.pk, "selected_option": (right if correct else wrong).pk}]},
        format="json",
    )


def complete(client, node):
    return client.post(reverse("node-complete", kwargs={"node_id": node.pk}), {}, format="json")


def review(client, member, submission, decision="Approved"):
    return client.post(
        reverse("teacher-task-review", kwargs={"org_id": member.organization_id, "submission_id": submission.pk}),
        {"decision": decision}, format="json",
    )


def submit_task(client, node):
    return client.post(
        reverse("task-submission", kwargs={"node_id": node.pk}),
        {"payload": {"paragraph": "work"}}, format="json",
    )


def assert_not_completed(member, node, course):
    assert not StudentNodeProgress.objects.filter(student=member, node=node, status="Completed").exists()
    assert not NodeCompletionReward.objects.filter(organization_member=member, node=node).exists()
    assert not Certificate.objects.filter(student=member.user, course=course).exists()


@pytest.mark.parametrize("sequence", [("task", "q1", "q2", "assessment"), ("assessment", "q2", "task", "q1")])
def test_all_requirements_are_required_in_any_order(setup, sequence):
    member, course, node, student, admin = setup
    q1 = make_quiz(node, "First")
    q2 = make_quiz(node, "Second")
    task = Task.objects.create(node=node, title="Lab")
    assessment = Assessment.objects.create(
        node=node, assignment_type="MCQ", prompt="Legacy", passing_score_percentage=70,
    )
    task_sub = TaskSubmission.objects.create(student=member, task=task, status="Pending")
    assessment_sub = AssignmentSubmission.objects.create(student=member, assessment=assessment, payload={})
    assert complete(student, node).status_code == 400

    def evaluate():
        assessment_sub.status = "Graded"
        assessment_sub.awarded_score = 100
        assessment_sub.save()
        reconcile_node_completion(member, node)

    steps = {
        "task": lambda: review(admin, member, task_sub),
        "q1": lambda: submit_quiz(student, q1),
        "q2": lambda: submit_quiz(student, q2),
        "assessment": evaluate,
    }
    for step in sequence[:-1]:
        response = steps[step]()
        if response is not None:
            assert response.status_code in (200, 201)
        assert complete(student, node).status_code == 400
        assert_not_completed(member, node, course)

    steps[sequence[-1]]()
    assert StudentNodeProgress.objects.get(student=member, node=node).status == "Completed"
    assert GamificationProfile.objects.get(organization_member=member).total_points == 10
    assert Certificate.objects.filter(student=member.user, course=course).count() == 1
    assert submit_quiz(student, q1, correct=False).status_code == 201
    assert complete(student, node).status_code == 200
    assert GamificationProfile.objects.get(organization_member=member).total_points == 10
    assert Certificate.objects.filter(student=member.user, course=course).count() == 1


def test_latest_task_submission_controls_completion_without_revoking_historical_awards(setup):
    member, course, node, student, admin = setup
    task = Task.objects.create(node=node, title="Lab")
    first = TaskSubmission.objects.create(student=member, task=task, status="Pending")
    assert review(admin, member, first).status_code == 200
    assert StudentNodeProgress.objects.get(student=member, node=node).status == "Completed"
    certificate_id = Certificate.objects.get(student=member.user, course=course).pk

    response = submit_task(student, node)
    assert response.status_code == 201
    second = TaskSubmission.objects.get(pk=response.data["id"])
    assert StudentNodeProgress.objects.get(student=member, node=node).status == "In_Progress"
    assert complete(student, node).status_code == 400
    assert review(admin, member, first).status_code == 200  # older approval cannot satisfy latest attempt
    assert StudentNodeProgress.objects.get(student=member, node=node).status == "In_Progress"
    assert review(admin, member, second).status_code == 200
    assert StudentNodeProgress.objects.get(student=member, node=node).status == "Completed"
    assert GamificationProfile.objects.get(organization_member=member).total_points == 10
    assert Certificate.objects.get(student=member.user, course=course).pk == certificate_id


@pytest.mark.parametrize("score", [-1, 101, 0, 100, None])
def test_trainer_task_score_must_be_percentage_or_unscored(setup, score):
    member, _, node, _, admin = setup
    task = Task.objects.create(node=node, title="Lab")
    submission = TaskSubmission.objects.create(student=member, task=task, status="Pending")
    response = admin.post(
        reverse("teacher-task-review", kwargs={"org_id": member.organization_id, "submission_id": submission.pk}),
        {"decision": "Approved", "awarded_score": score}, format="json",
    )
    submission.refresh_from_db()
    if score is not None and not 0 <= score <= 100:
        assert response.status_code == 400
        assert submission.status == "Pending"
        assert submission.awarded_score is None
    else:
        assert response.status_code == 200
        assert submission.status == "Approved"
        assert submission.awarded_score == score


def test_stale_progress_cannot_issue_credential_or_points(setup):
    member, course, node, _, _ = setup
    make_quiz(node)
    StudentNodeProgress.objects.create(student=member, node=node, status="Completed")
    assert not NodeCompletionReward.objects.filter(organization_member=member, node=node).exists()
    cert, created, _ = get_or_create_course_certificate(member.user, course)
    assert cert is None and created is False


def test_plain_reading_only_completes_explicitly(setup):
    member, course, node, student, _ = setup
    LearningMaterial.objects.create(node=node, content_type="Doc")
    assert not reconcile_node_completion(member, node)
    assert_not_completed(member, node, course)
    assert complete(student, node).status_code == 200
    assert Certificate.objects.filter(student=member.user, course=course).exists()


def test_wrong_autograded_answer_does_not_pass_default_zero_threshold(setup):
    member, course, node, student, _ = setup
    assessment = Assessment.objects.create(node=node, assignment_type="MCQ", prompt="Question")
    AssignmentSubmission.objects.create(
        student=member, assessment=assessment, status="Graded", awarded_score=0, payload={},
    )
    assert not reconcile_node_completion(member, node)
    assert complete(student, node).status_code == 400
    assert_not_completed(member, node, course)


@pytest.mark.parametrize("withdrawal", ["member", "user", "organization", "course", "node"])
def test_withdrawn_work_may_not_award_new_progress_or_credential(setup, withdrawal):
    member, course, node, _, _ = setup
    quiz, _, _, _ = make_quiz(node)
    QuizSubmission.objects.create(student=member, quiz=quiz, status="Passed", passed=True, score=100)
    if withdrawal == "member":
        OrganizationMember.objects.filter(pk=member.pk).update(is_active=False)
    elif withdrawal == "user":
        User.objects.filter(pk=member.user_id).update(is_active=False)
    elif withdrawal == "organization":
        Organization.objects.filter(pk=course.organization_id).update(is_active=False)
    elif withdrawal == "course":
        Course.objects.filter(pk=course.pk).update(status="Archived")
    else:
        Node.objects.filter(pk=node.pk).update(is_deleted=True)
    node = Node.all_objects.get(pk=node.pk)
    course.refresh_from_db()
    assert not reconcile_node_completion(member, node)
    assert_not_completed(member, node, course)


def test_quiz_attempt_rolls_back_all_writes_on_failure(setup, monkeypatch):
    member, course, node, student, _ = setup
    data = make_quiz(node)
    original = QuizSubmissionSerializer._calculate_correct_count

    def fail(*args):
        raise RuntimeError("synthetic failure after persisting answers")

    monkeypatch.setattr(QuizSubmissionSerializer, "_calculate_correct_count", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        submit_quiz(student, data)
    assert not QuizSubmission.all_objects.filter(student=member, quiz=data[0]).exists()
    assert not QuizAnswer.all_objects.filter(submission__quiz=data[0]).exists()
    assert_not_completed(member, node, course)
    monkeypatch.setattr(QuizSubmissionSerializer, "_calculate_correct_count", original)
    assert submit_quiz(student, data).data["attempt_number"] == 1


def test_attempt_numbers_include_tombstones_and_enforce_uniqueness(setup):
    member, _, node, student, _ = setup
    data = make_quiz(node)
    assert submit_quiz(student, data).data["attempt_number"] == 1
    QuizSubmission.objects.get(student=member, quiz=data[0]).delete()
    assert submit_quiz(student, data).data["attempt_number"] == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        QuizSubmission.objects.create(student=member, quiz=data[0], attempt_number=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        QuizSubmission.objects.create(student=member, quiz=data[0], attempt_number=0)


@pytest.mark.django_db(transaction=True)
def test_concurrent_quiz_attempts_are_distinct_and_award_once(setup):
    member, course, node, _, _ = setup
    quiz, question, option, _ = make_quiz(node)
    gate = Barrier(2)
    member_pk, quiz_pk, question_pk, option_pk = member.pk, quiz.pk, question.pk, option.pk

    def submit():
        close_old_connections()
        try:
            learner = OrganizationMember.objects.get(pk=member_pk)
            quiz_obj = Quiz.objects.get(pk=quiz_pk)
            q = QuizQuestion.objects.get(pk=question_pk)
            o = QuizOption.objects.get(pk=option_pk)
            gate.wait(timeout=10)
            result = QuizSubmissionSerializer().create(
                {"student": learner, "quiz": quiz_obj, "answers": [{"question": q, "selected_option": o}]}
            )
            return result.attempt_number
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = sorted(pool.map(lambda _: submit(), range(2)))
    assert attempts == [1, 2]
    assert QuizSubmission.objects.filter(student=member, quiz=quiz).count() == 2
    assert GamificationProfile.objects.get(organization_member=member).total_points == 10
    assert Certificate.objects.filter(student=member.user, course=course).count() == 1
