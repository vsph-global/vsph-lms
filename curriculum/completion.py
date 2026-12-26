# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""One completion policy for manual completion, grading, and certificates."""

from django.db import transaction
from organizations.models import OrganizationMember
from .models import Assessment, AssignmentSubmission, Node, Quiz, QuizSubmission, StudentNodeProgress, Task, TaskSubmission


def _ineligible_reason(member, node):
    course = node.module.course
    if member.organization_id != course.organization_id:
        return "Node and learner belong to different organizations."
    if (member.is_deleted or not member.is_active or not member.user.is_active
            or member.user.is_deleted or not member.organization.is_active
            or member.organization.is_deleted):
        return "Learner membership is not active."
    if (node.is_deleted or node.module.is_deleted or course.is_deleted
            or course.status == "Archived" or (node.chapter_id and node.chapter.is_deleted)):
        return "Node is not available for completion."
    return None


def node_requirements(member, node):
    """Return (has graded requirements, unmet reason or None) for one membership."""
    ineligible = _ineligible_reason(member, node)
    if ineligible:
        return False, ineligible

    assessment = Assessment.objects.filter(node=node).first()
    task = Task.objects.filter(node=node).first()
    quizzes = Quiz.objects.filter(node=node)
    has_requirements = assessment is not None or task is not None or quizzes.exists()

    if assessment:
        threshold = assessment.passing_score_percentage
        if not 0 <= threshold <= 100:
            return has_requirements, "Assessment passing score is invalid."
        # Auto-graded answers earn zero when incorrect. A default threshold of
        # zero must not turn a wrong answer into a successful assessment.
        if assessment.assignment_type in ("MCQ", "Short Answer"):
            threshold = max(1, threshold)
        if not AssignmentSubmission.objects.filter(
            student=member,
            assessment=assessment,
            status="Graded",
            awarded_score__gte=threshold,
            awarded_score__lte=100,
        ).exists():
            return has_requirements, "Cannot complete node with pending assessment."

    if task:
        latest = TaskSubmission.objects.filter(student=member, task=task).order_by(
            "-submitted_at", "-pk",
        ).first()
        if latest is None or latest.status not in ("Approved", "Graded"):
            return has_requirements, f"Task '{task.title}' is pending trainer review."

    passed_quizzes = QuizSubmission.objects.filter(
        student=member, quiz__in=quizzes, status="Passed",
    ).values("quiz_id")
    if quizzes.exclude(id__in=passed_quizzes).exists():
        return has_requirements, "Cannot complete node until all quizzes are passed."
    return has_requirements, None


@transaction.atomic
def reconcile_node_completion(member, node, *, manual=False):
    """Evaluate all required work; only explicit completion finishes a reading node.

    Acquire the same membership lock as the grading paths so concurrent passes
    or reviews cannot each miss work committed by the other. Failed retakes do
    not undo earlier passing attempts. Existing rewards and certificates are
    retained as historical records.
    """
    member = OrganizationMember.objects.select_for_update().filter(pk=member.pk).first()
    # Reload the content hierarchy rather than trust cached status on a
    # previously-loaded node in the grading worker.
    node = Node.all_objects.select_related("module__course", "chapter").get(pk=node.pk)
    if member is None or _ineligible_reason(member, node):
        return False
    has_requirements, unmet = node_requirements(member, node)

    if not manual and not has_requirements:
        return StudentNodeProgress.objects.filter(
            student=member, node=node, status="Completed",
        ).exists()

    target = "In_Progress" if unmet else "Completed"
    progress, created = StudentNodeProgress.objects.get_or_create(
        student=member, node=node, defaults={"status": target},
    )
    if not created and (progress.status != target or target == "Completed"):
        progress.status = target
        progress.save(update_fields=["status", "last_accessed"])

    return target == "Completed"
