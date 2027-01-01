# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Real HTTP/domain events and post-commit synthetic transport tests."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import Assessment, AssignmentSubmission, Course, Module, Node, Task, TaskSubmission
from curriculum.tasks import auto_evaluate_submission
from gamification.models import Certificate
from gamification.utils import get_or_create_course_certificate
from lms_core.email_utils import EmailDeliveryError
from lms_core.notification_emails import (
    queue_batch_enrollment, render_deadline_digest,
)
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role


pytestmark = pytest.mark.django_db(transaction=True)
TRANSPORT = "lms_core.notification_emails.send_html_email_via_ses"


@pytest.fixture
def world(settings):
    settings.LMS_EMAIL_DISABLED = False
    settings.FRONTEND_URL = "https://app.vsph.in"
    org = Organization.objects.create(name="Org <Demo>")
    other = Organization.objects.create(name="Other")
    admin = User.objects.create_superuser(email="owner@notice.test", password="synthetic-password")
    role = Role.objects.get_or_create(name="student")[0]
    learner = User.objects.create_user(email="learner@notice.test", first_name="<Learner>")
    member = OrganizationMember.objects.create(organization=org, user=learner, role=role)
    unrelated = User.objects.create_user(email="other@notice.test")
    wrong = OrganizationMember.objects.create(organization=other, user=unrelated, role=role)
    today = timezone.localdate()
    batch = Batch.objects.create(organization=org, name="Batch <One>",
                                 start_date=today - timedelta(days=1), end_date=today + timedelta(days=30))
    course = Course.objects.create(organization=org, title="Course <A>", status="Published")
    batch.courses.add(course)
    module = Module.objects.create(course=course, title="Module")
    node = Node.objects.create(module=module, title="Task Node")
    client = APIClient()
    client.force_authenticate(admin)
    return org, member, wrong, batch, course, node, client


def enroll(world):
    _, member, _, batch, *_ = world
    return BatchStudent.objects.create(batch=batch, student=member)


def assert_notice(call, member, title):
    kwargs = call.kwargs
    assert not connection.in_atomic_block
    assert kwargs["recipient_list"] == [member.user.email]
    assert kwargs["organization"].pk == member.organization_id
    assert kwargs["subject"] == title
    assert "https://app.vsph.in/lms/" in kwargs["text_body"]
    assert "https://app.vsph.in/lms/" in kwargs["html_body"]
    assert "&lt;Learner&gt;" in kwargs["html_body"]
    assert "<Learner>" not in kwargs["html_body"]
    assert "#001B44" in kwargs["html_body"]
    return kwargs


def test_batch_enrollment_commits_once_no_duplicate_and_no_rollback(world):
    org, member, _, batch, *_, client = world
    url = reverse("organization-batch-students-list", kwargs={"org_pk": org.pk, "batch_pk": batch.pk})
    data = {"students": [{"email": member.user.email, "first_name": "<Learner>"}]}
    with patch(TRANSPORT) as send, patch("organizations.views._send_invite_link") as invite:
        with transaction.atomic():
            assert client.post(url, data, format="json").status_code == 201
            send.assert_not_called()
        send.assert_called_once()
        invite.assert_not_called()
        call = assert_notice(send.call_args, member, "You have been enrolled in a batch")
        assert "Batch &lt;One&gt;" in call["html_body"]
        assert "Course &lt;A&gt;" in call["html_body"]
        assert client.post(url, data, format="json").status_code == 400
        send.assert_called_once()


def test_transport_failure_does_not_rollback_and_retry_does_not_mail_again(world):
    org, member, _, batch, *_, client = world
    url = reverse("organization-batch-students-list", kwargs={"org_pk": org.pk, "batch_pk": batch.pk})
    data = {"students": [{"email": member.user.email, "first_name": "<Learner>"}]}
    with patch(TRANSPORT, side_effect=EmailDeliveryError()) as send:
        assert client.post(url, data, format="json").status_code == 201
        assert BatchStudent.objects.filter(batch=batch, student=member).count() == 1
        send.assert_called_once()
        assert client.post(url, data, format="json").status_code == 400
        send.assert_called_once()


def test_alternate_student_create_and_edit_enrollment_notify_only_new_records(world):
    org, _, _, batch, *_, client = world
    user = User.objects.create_user(email="second@notice.test", first_name="<Learner>")
    url = reverse("organization-students-list", kwargs={"org_pk": org.pk})
    data = {"email": user.email, "first_name": "<Learner>", "batch_ids": [batch.pk]}
    with patch(TRANSPORT) as send, patch("organizations.views._send_invite_link") as invite:
        assert client.post(url, data, format="json").status_code == 201
        member = OrganizationMember.objects.get(organization=org, user=user)
        send.assert_called_once()
        assert_notice(send.call_args, member, "You have been enrolled in a batch")
        invite.assert_not_called()
        detail = reverse("organization-students-detail", kwargs={"org_pk": org.pk, "pk": user.pk})
        assert client.patch(detail, {"batch_ids": [batch.pk]}, format="json").status_code == 200
        send.assert_called_once()
        second = Batch.objects.create(organization=org, name="Second",
                                      start_date=batch.start_date, end_date=batch.end_date)
        assert client.patch(detail, {"batch_ids": [batch.pk, second.pk]}, format="json").status_code == 200
        assert send.call_count == 2
        assert "Second" in send.call_args.kwargs["text_body"]


def test_rollback_and_cross_tenant_or_disabled_recipient_do_not_notify(world):
    _, member, wrong, batch, *_ = world
    with patch(TRANSPORT) as send:
        with pytest.raises(RuntimeError), transaction.atomic():
            queue_batch_enrollment(BatchStudent.objects.create(batch=batch, student=member))
            raise RuntimeError("synthetic rollback")
        send.assert_not_called()
        # A legacy inconsistent FK must never disclose the other tenant.
        cross = BatchStudent.all_objects.create(batch=batch, student=wrong)
        queue_batch_enrollment(cross)
        send.assert_not_called()
        enrollment = enroll(world)
        member.user.is_active = False
        member.user.save(update_fields=["is_active"])
        queue_batch_enrollment(enrollment)
        send.assert_not_called()


def test_batch_schedule_or_added_course_only_notifies_actual_active_enrollees(world):
    org, member, wrong, batch, course, _, client = world
    enroll(world)
    BatchStudent.all_objects.create(batch=batch, student=wrong)
    additional = Course.objects.create(organization=org, title="Course B", status="Published")
    url = reverse("organization-batches-detail", kwargs={"org_pk": org.pk, "pk": batch.pk})
    end = (batch.end_date + timedelta(days=2)).isoformat()
    with patch(TRANSPORT) as send:
        # Unrelated edit is not a notice.
        assert client.patch(url, {"name": "Renamed"}, format="json").status_code == 200
        send.assert_not_called()
        with transaction.atomic():
            response = client.patch(url, {"end_date": end, "courses": [course.pk, additional.pk]}, format="json")
            assert response.status_code == 200
            send.assert_not_called()
        send.assert_called_once()
        kwargs = assert_notice(send.call_args, member, "Your batch schedule has changed")
        assert end in kwargs["html_body"] and "Course B" in kwargs["html_body"]
        assert client.patch(url, {"end_date": end, "courses": [course.pk, additional.pk]}, format="json").status_code == 200
        send.assert_called_once()


def test_new_broadcast_fanout_suppresses_entire_over_limit_notice(world):
    org, member, _, batch, _, _, client = world
    enroll(world)
    other_user = User.objects.create_user(email="another@notice.test")
    other_member = OrganizationMember.objects.create(organization=org, user=other_user, role=member.role)
    BatchStudent.objects.create(batch=batch, student=other_member)
    url = reverse("organization-batches-detail", kwargs={"org_pk": org.pk, "pk": batch.pk})
    with patch("lms_core.notification_emails.MAX_FANOUT", 1), patch(TRANSPORT) as send:
        assert client.patch(url, {"end_date": (batch.end_date + timedelta(days=2)).isoformat()}, format="json").status_code == 200
        send.assert_not_called()


def test_course_assignment_through_course_endpoint_is_once_per_learner(world):
    org, member, _, batch, _, _, client = world
    enroll(world)
    second = Batch.objects.create(organization=org, name="Second", start_date=batch.start_date, end_date=batch.end_date)
    BatchStudent.objects.create(batch=second, student=member)
    course = Course.objects.create(organization=org, title="New", status="Draft")
    url = reverse("course-detail", kwargs={"org_id": org.pk, "course_id": course.pk})
    with patch(TRANSPORT) as send:
        assert client.patch(url, {"batches": [batch.pk, second.pk]}, format="json").status_code == 200
        send.assert_not_called()
        assert client.patch(url, {"status": "Published"}, format="json").status_code == 200
        send.assert_called_once()
        assert_notice(send.call_args, member, "A new course has been assigned")
        assert client.patch(url, {"batches": [batch.pk, second.pk]}, format="json").status_code == 200
        send.assert_called_once()


def test_task_feedback_notice_only_after_meaningful_change_no_sensitive_feedback(world):
    org, member, _, _, _, node, client = world
    enroll(world)
    task = Task.objects.create(node=node, title="Task")
    submission = TaskSubmission.objects.create(task=task, student=member)
    url = reverse("teacher-task-review", kwargs={"org_id": org.pk, "submission_id": submission.pk})
    payload = {"decision": "Rejected", "awarded_score": 10, "feedback": "private comments"}
    with patch(TRANSPORT) as send:
        with transaction.atomic():
            assert client.post(url, payload, format="json").status_code == 200
            send.assert_not_called()
        send.assert_called_once()
        kwargs = assert_notice(send.call_args, member, "Your assignment feedback is ready")
        assert "private comments" not in kwargs["html_body"] + kwargs["text_body"]
        assert client.post(url, payload, format="json").status_code == 200
        send.assert_called_once()
        assert client.post(url, {**payload, "feedback": "Updated private comments"}, format="json").status_code == 200
        assert send.call_count == 2


def test_real_grade_and_certificate_creation_each_notify_once(world):
    org, member, _, _, course, node, _ = world
    enroll(world)
    assessment = Assessment.objects.create(node=node, prompt="Question", assignment_type="MCQ",
                                         expected_answer_schema={"correct_option_id": 1, "points": 10},
                                         max_attempts=2, passing_score_percentage=50)
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member,
                                                      payload={"selected_option_id": 1})
    with patch(TRANSPORT) as send:
        auto_evaluate_submission(submission.pk)
        assert AssignmentSubmission.objects.get(pk=submission.pk).status == "Graded"
        by_title = {c.kwargs["subject"]: c for c in send.call_args_list}
        assert set(by_title) == {"Your assignment result is ready", "Your certificate is ready"}
        assert_notice(by_title["Your assignment result is ready"], member, "Your assignment result is ready")
        notice = assert_notice(by_title["Your certificate is ready"], member, "Your certificate is ready")
        certificate = Certificate.objects.get(student=member.user, course=course, organization=org)
        assert certificate.certificate_id not in notice["html_body"] + notice["text_body"]
        auto_evaluate_submission(submission.pk)
        get_or_create_course_certificate(member.user, course, org)
        assert send.call_count == 2


def test_manual_review_and_disabled_delivery_do_not_send(world, settings):
    _, member, _, _, _, node, _ = world
    enroll(world)
    assessment = Assessment.objects.create(node=node, prompt="File", assignment_type="FileUpload")
    submission = AssignmentSubmission.objects.create(assessment=assessment, student=member, payload={})
    with patch(TRANSPORT) as send:
        auto_evaluate_submission(submission.pk)
        send.assert_not_called()
        settings.LMS_EMAIL_DISABLED = True
        queue_batch_enrollment(BatchStudent.objects.get(student=member))
        send.assert_not_called()


def test_deadline_digest_is_opt_in_renderer_only(world):
    _, member, *_ = world
    deadlines = [("Deadline <A>", timezone.localdate())]
    with patch(TRANSPORT) as send:
        assert render_deadline_digest(member=member, deadlines=deadlines) is None
        result = render_deadline_digest(member=member, deadlines=deadlines, opted_in=True)
        assert result["subject"] == "Your upcoming learning deadlines"
        assert "Deadline &lt;A&gt;" in result["html_body"]
        assert result["html_body"].count("Deadline <A>") == 0
        send.assert_not_called()
