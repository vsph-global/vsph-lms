# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import logging
import math

from celery import shared_task
from django.db import OperationalError, transaction
from django.utils import timezone

from organizations.models import OrganizationMember
from .models import AssignmentSubmission, NEEDS_MANUAL_REVIEW

logger = logging.getLogger(__name__)


class InvalidAutoGrade(ValueError):
    """A configured answer or submitted payload cannot be graded reliably."""


def _is_option_id(value):
    # Support numeric and string option IDs, but never bools, nulls or blanks.
    return (type(value) is int and value >= 0) or (isinstance(value, str) and bool(value.strip()))


def _grade_percentage(assessment, payload):
    """Return a percentage (0 or 100) for a valid all-or-nothing answer.

    Newly graded submissions store percentages, not the old raw configured
    points. Previously graded submissions are not silently converted.
    """
    schema = assessment.expected_answer_schema
    if not isinstance(schema, dict) or not 0 <= assessment.passing_score_percentage <= 100:
        raise InvalidAutoGrade('Invalid assessment settings.')

    points = schema.get('points')
    if not ((type(points) is int and points > 0) or
            (type(points) is float and math.isfinite(points) and points > 0)):
        raise InvalidAutoGrade('Invalid assessment points.')
    if not isinstance(payload, dict):
        raise InvalidAutoGrade('Invalid answer payload.')

    if assessment.assignment_type == 'MCQ':
        correct = schema.get('correct_option_id')
        selected = payload.get('selected_option_id')
        if not _is_option_id(correct) or not _is_option_id(selected):
            raise InvalidAutoGrade('Missing or invalid option identifier.')
        return 100 if str(selected) == str(correct) else 0

    if assessment.assignment_type == 'Short Answer':
        keywords = schema.get('required_keywords')
        answer = payload.get('answer_text')
        if not isinstance(keywords, list) or not keywords or not all(
            isinstance(keyword, str) and keyword.strip() for keyword in keywords
        ):
            raise InvalidAutoGrade('Missing or invalid answer keywords.')
        if not isinstance(answer, str) or not answer.strip():
            raise InvalidAutoGrade('Missing or invalid text answer.')
        answer = answer.casefold()
        return 100 if all(k.strip().casefold() in answer for k in keywords) else 0

    raise InvalidAutoGrade('Unsupported assignment type.')


def enqueue_assignment_submission(submission_id):
    """Dispatch an already committed submission; Pending remains recoverable."""
    try:
        auto_evaluate_submission.delay(submission_id)
    except Exception:
        logger.exception('Could not enqueue assignment submission %s; left Pending for recovery.', submission_id)
        return False
    return True


def _mark_manual_review(submission):
    submission.status = NEEDS_MANUAL_REVIEW
    submission.awarded_score = None
    submission.graded_at = None
    submission.save(update_fields=['status', 'awarded_score', 'graded_at'])


@transaction.atomic
def evaluate_assignment_submission(submission_id):
    """Grade one Pending submission atomically; safe to run more than once."""
    student_id = AssignmentSubmission.objects.filter(pk=submission_id).values_list('student_id', flat=True).first()
    if student_id is None:
        logger.warning('Assignment submission %s not found.', submission_id)
        return

    # Match the completion service lock order across quiz, assignment and task grading.
    member = OrganizationMember.all_objects.select_for_update().filter(uuid=student_id).first()
    if member is None:
        logger.warning('Membership for assignment submission %s not found.', submission_id)
        return
    submission = AssignmentSubmission.objects.select_for_update().filter(pk=submission_id, student=member).first()
    if submission is None or submission.status != 'Pending':
        return

    assessment = submission.assessment
    node = assessment.node
    if member.organization_id != node.module.course.organization_id or member.is_deleted:
        logger.error('Assignment submission %s has an invalid membership; requires review.', submission_id)
        _mark_manual_review(submission)
    elif assessment.assignment_type == 'FileUpload':
        _mark_manual_review(submission)
    else:
        try:
            score = _grade_percentage(assessment, submission.payload)
        except InvalidAutoGrade as exc:
            logger.warning('Assignment submission %s requires review: %s', submission_id, exc)
            _mark_manual_review(submission)
        else:
            submission.awarded_score = score
            submission.status = 'Graded'
            submission.graded_at = timezone.now()
            submission.save(update_fields=['awarded_score', 'status', 'graded_at'])
            from .completion import reconcile_node_completion
            # The shared completion policy re-checks the learner and content
            # status; delayed work can be graded without awarding new progress
            # to inactive learners or on archived content.
            if not assessment.is_deleted:
                reconcile_node_completion(member, node)
                from lms_core.notification_emails import queue_assignment_result
                queue_assignment_result(submission)

    return f'Processed Submission ID: {submission_id} | Status: {submission.status}'


@shared_task(autoretry_for=(OperationalError,), retry_backoff=True, retry_kwargs={'max_retries': 5})
def auto_evaluate_submission(submission_id):
    """Background worker entry point for recoverable assignment grading."""
    return evaluate_assignment_submission(submission_id)
