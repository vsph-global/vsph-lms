# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Transactional, best-effort notices for real LMS learner events.

Only committed domain changes call the queue helpers. Re-read the addressed
record and its relationships after commit; never trust request-supplied email,
organization or URL. This is not a durable mail outbox and does not retry
failed sends. Digest rendering alone is intentionally not a scheduler.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from lms_core.email_utils import (
    build_frontend_url, render_branded_assignment_email, render_branded_email,
    send_html_email_via_ses,
)

logger = logging.getLogger(__name__)
FOOTER_NOTE = "If you have questions, contact your training coordinator."
# New fan-out operations must stay bounded for the current synchronous
# transport. A large fan-out needs a durable, rate-limited outbox first.
MAX_FANOUT = 25


def _defer(kind, action, *args):
    def deliver():
        if getattr(settings, "LMS_EMAIL_DISABLED", False):
            return
        try:
            action(*args)
        except Exception:
            # Provider or ORM exceptions must not log recipients or content,
            # and cannot roll back the already committed learning event.
            logger.warning("Could not prepare LMS notice: %s", kind)
    transaction.on_commit(deliver)


def _send(kind, member, *, title, intro, cta_label="Open LMS", batch=None, courses=()):
    user = member.user
    organization = member.organization
    common = dict(
        title=title, intro=intro, cta_label=cta_label,
        cta_url=build_frontend_url("/lms/"), recipient_email=user.email,
        recipient_name=user.get_full_name() or user.email,
        organization=organization, footer_note=FOOTER_NOTE,
    )
    text = f"{intro}\n\n{organization.name}"
    if batch is not None:
        html = render_branded_assignment_email(
            **common, batch_name=batch.name, start_date=batch.start_date.isoformat(),
            end_date=batch.end_date.isoformat(), courses=list(courses),
        )
        text += f"\nBatch: {batch.name}\nStart date: {batch.start_date.isoformat()}\nEnd date: {batch.end_date.isoformat()}"
        if courses:
            text += "\nAssigned courses:\n" + "\n".join(courses)
    else:
        html = render_branded_email(**common)
    text += f"\n\n{cta_label}: {common['cta_url']}\n\n{FOOTER_NOTE}"
    try:
        send_html_email_via_ses(
            subject=title, text_body=text, html_body=html,
            recipient_list=[user.email], organization=organization,
        )
    except Exception:
        logger.warning("Could not deliver LMS notice: %s", kind)


def _members():
    from organizations.models import OrganizationMember
    return OrganizationMember.objects.filter(
        is_active=True, user__is_active=True, user__is_deleted=False,
        user__status="active", user__must_change_password=False,
        organization__is_active=True, organization__is_deleted=False,
    ).select_related("user", "organization")


def _enrollments():
    from organizations.models import BatchStudent
    return BatchStudent.objects.filter(
        is_active=True, batch__is_active=True, batch__is_deleted=False,
        batch__organization__is_active=True, batch__organization__is_deleted=False,
        student__is_active=True, student__is_deleted=False,
        student__user__is_active=True, student__user__is_deleted=False,
        student__user__status="active", student__user__must_change_password=False,
        student__organization_id=F("batch__organization_id"),
    ).select_related("batch", "student__user", "student__organization")


def _course_titles(batch):
    return tuple(batch.courses.filter(
        organization_id=batch.organization_id, status="Published",
    ).order_by("title", "pk").values_list("title", flat=True))


def queue_batch_enrollment(enrollment):
    """A newly created or moved enrollment; never an unchanged update."""
    _defer("batch enrollment", _deliver_batch_enrollment, enrollment.pk,
           enrollment.batch_id, enrollment.student_id)


def _deliver_batch_enrollment(enrollment_id, batch_id, member_id):
    record = _enrollments().filter(
        pk=enrollment_id, batch_id=batch_id, student_id=member_id,
        batch__end_date__gte=timezone.localdate(),
    ).first()
    if record:
        batch = record.batch
        _send("batch enrollment", record.student, title="You have been enrolled in a batch",
              intro="A batch has been assigned to you. Sign in to see your learning schedule and published courses.",
              batch=batch, courses=_course_titles(batch))


def queue_batch_change(batch, old_dates, added_course_ids):
    """One notice per learner for the committed batch update."""
    dates = (batch.start_date, batch.end_date)
    schedule_changed = old_dates != dates
    if schedule_changed or added_course_ids:
        _defer("batch change", _deliver_batch_change, batch.pk, dates, schedule_changed,
               tuple(added_course_ids))


def _deliver_batch_change(batch_id, dates, schedule_changed, added_ids):
    from organizations.models import Batch
    batch = Batch.objects.filter(pk=batch_id, is_active=True,
                                 organization__is_active=True, organization__is_deleted=False).first()
    if not batch or (batch.start_date, batch.end_date) != dates:
        return
    added = batch.courses.filter(pk__in=added_ids, status="Published",
                                 organization_id=batch.organization_id).exists()
    if not schedule_changed and (not added or batch.end_date < timezone.localdate()):
        return
    title = "Your batch schedule has changed" if schedule_changed else "New courses in your batch"
    intro = ("Your batch dates have been updated. The new schedule is shown below."
             if schedule_changed else "New published courses have been assigned to your batch.")
    if schedule_changed and added:
        intro += " New published courses have also been added."
    courses = _course_titles(batch)
    records = list(_enrollments().filter(batch_id=batch_id).order_by("pk")[:MAX_FANOUT + 1])
    if len(records) > MAX_FANOUT:
        logger.warning("LMS batch change notice omitted: fan-out limit exceeded")
        return
    for record in records:
        _send("batch change", record.student, title=title, intro=intro, batch=batch, courses=courses)


def queue_course_assignment(course, batch_ids, previously_assigned_batch_ids=()):
    """Course-side assignment/publication; group by learner, not by batch."""
    if batch_ids and course.status == "Published":
        _defer("course assignment", _deliver_course_assignment, course.pk,
               tuple(batch_ids), tuple(previously_assigned_batch_ids))


def _deliver_course_assignment(course_id, batch_ids, prior_batch_ids):
    from curriculum.models import Course
    course = Course.objects.filter(pk=course_id, status="Published",
                                   organization__is_active=True, organization__is_deleted=False).first()
    if not course:
        return
    eligible = _enrollments().filter(batch__organization_id=course.organization_id,
                                    batch__end_date__gte=timezone.localdate(),
                                    batch__courses=course)
    prior = eligible.filter(batch_id__in=prior_batch_ids).values("student_id")
    member_ids = list(eligible.filter(batch_id__in=batch_ids).exclude(student_id__in=prior)
                      .order_by("student_id").values_list("student_id", flat=True).distinct()[:MAX_FANOUT + 1])
    if len(member_ids) > MAX_FANOUT:
        logger.warning("LMS course assignment notice omitted: fan-out limit exceeded")
        return
    for member in _members().filter(uuid__in=member_ids, organization_id=course.organization_id).order_by("uuid"):
        _send("course assignment", member, title="A new course has been assigned",
              intro=f"The course '{course.title}' has been assigned to your learning path. Sign in to see its details.")


def queue_assignment_result(submission, *, manual=False):
    if submission.graded_at:
        _defer("assignment result", _deliver_assignment_result, submission.pk,
               submission.student_id, submission.graded_at, manual)


def _deliver_assignment_result(submission_id, member_id, graded_at, manual):
    from curriculum.models import AssignmentSubmission, TaskSubmission
    model = TaskSubmission if manual else AssignmentSubmission
    path = "task" if manual else "assessment"
    terminal = ("Approved", "Rejected", "Graded") if manual else ("Graded",)
    submission = model.objects.filter(
        pk=submission_id, student_id=member_id, graded_at=graded_at, status__in=terminal,
        **{f"{path}__is_deleted": False, f"{path}__node__is_deleted": False,
           f"{path}__node__module__is_deleted": False,
           f"{path}__node__module__course__is_deleted": False,
           f"{path}__node__module__course__status": "Published"},
    ).select_related(f"{path}__node__module__course").first()
    if not submission:
        return
    course = getattr(submission, path).node.module.course
    member = _members().filter(uuid=member_id, organization_id=course.organization_id).first()
    if not member:
        return
    # Proof of current course access, not just a historical submission.
    today = timezone.localdate()
    if not _enrollments().filter(student_id=member_id, batch__organization_id=course.organization_id,
                                 batch__start_date__lte=today, batch__end_date__gte=today).filter(
                                     Q(batch__courses=course) | Q(course=course)).exists():
        return
    title = "Your assignment feedback is ready" if manual else "Your assignment result is ready"
    _send("assignment result", member, title=title,
          intro="An assignment you submitted has been reviewed. Sign in to the LMS to view the details securely."
          if manual else "An assignment you submitted has been graded. Sign in to the LMS to view your result securely.",
          cta_label="View in LMS")


def queue_certificate_ready(certificate):
    """Only call when the certificate is actually created."""
    _defer("certificate", _deliver_certificate, certificate.pk, certificate.student_id,
           certificate.organization_id, certificate.course_id)


def _deliver_certificate(certificate_id, user_id, organization_id, course_id):
    from gamification.models import Certificate
    certificate = Certificate.objects.filter(
        pk=certificate_id, student_id=user_id, organization_id=organization_id,
        course_id=course_id, course__organization_id=organization_id,
        course__is_deleted=False,
    ).select_related("course").first()
    member = _members().filter(user_id=user_id, organization_id=organization_id).first()
    if certificate and member:
        _send("certificate", member, title="Your certificate is ready",
              intro=f"Your certificate for '{certificate.course.title}' is available. Sign in to the LMS to view it.",
              cta_label="View in LMS")


def render_deadline_digest(*, member, deadlines, opted_in=False):
    """Renderer contract only; no preference, schedule or dispatch exists yet.

    The future scheduler must build a tenant-authorized list and obtain a real
    opt-in before invoking this. The default returns no message.
    """
    if not opted_in or not deadlines:
        return None
    title = "Your upcoming learning deadlines"
    intro = "Upcoming deadlines: " + "; ".join(f"{name} ({due.isoformat()})" for name, due in deadlines)
    url = build_frontend_url("/lms/")
    return dict(
        subject=title, text_body=f"{intro}\n\nOpen LMS: {url}",
        html_body=render_branded_email(
            title=title, intro=intro, cta_label="Open LMS", cta_url=url,
            recipient_email=member.user.email, recipient_name=member.user.get_full_name() or member.user.email,
            organization=member.organization, footer_note=FOOTER_NOTE,
        ),
    )
