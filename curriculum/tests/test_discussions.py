# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import date, timedelta

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import Course, DiscussionReply, DiscussionThread
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role


@pytest.fixture
def discussion_setup(db):
    org = Organization.objects.create(name="Discuss Org", slug="discuss-org", contact_email="d@org.com")
    admin_role, _ = Role.objects.get_or_create(name="org_admin")
    teacher_role, _ = Role.objects.get_or_create(name="teacher")
    student_role, _ = Role.objects.get_or_create(name="student")

    teacher = User.objects.create_user(email="teacher@discuss.com", password="pw", first_name="Tina", last_name="Trainer")
    student = User.objects.create_user(email="student@discuss.com", password="pw", first_name="Sam", last_name="Student")
    outsider = User.objects.create_user(email="outsider@discuss.com", password="pw", first_name="Oscar", last_name="Outsider")

    teacher_member = OrganizationMember.objects.create(user=teacher, organization=org, role=teacher_role)
    student_member = OrganizationMember.objects.create(user=student, organization=org, role=student_role)
    OrganizationMember.objects.create(user=outsider, organization=org, role=student_role)

    course = Course.objects.create(organization=org, title="Discuss Course", status="Published")
    course.teachers.add(teacher_member)
    batch = Batch.objects.create(
        organization=org,
        name="Discuss Batch",
        start_date=date.today() - timedelta(days=1),
        end_date=date.today() + timedelta(days=30),
    )
    batch.courses.add(course)
    BatchStudent.objects.create(batch=batch, student=student_member)

    return {
        "org": org,
        "course": course,
        "teacher": teacher,
        "student": student,
        "outsider": outsider,
    }


def _threads_url(org, course):
    return f"/lms/api/organizations/{org.id}/courses/{course.id}/discussions/"


@pytest.mark.django_db
def test_teacher_and_enrolled_student_can_discuss(discussion_setup):
    org = discussion_setup["org"]
    course = discussion_setup["course"]
    threads_url = _threads_url(org, course)

    teacher_client = APIClient()
    teacher_client.force_authenticate(discussion_setup["teacher"])
    res = teacher_client.post(threads_url, {"title": "Welcome", "body": "Ask questions here."}, format="json")
    assert res.status_code == status.HTTP_201_CREATED
    assert res.data["author_name"] == "Tina Trainer"
    assert res.data["author_role"] == "teacher"
    thread_id = res.data["id"]

    student_client = APIClient()
    student_client.force_authenticate(discussion_setup["student"])
    res = student_client.get(threads_url)
    assert res.status_code == status.HTTP_200_OK
    assert len(res.data) == 1
    assert res.data[0]["title"] == "Welcome"

    reply_url = f"{threads_url}{thread_id}/replies/"
    res = student_client.post(reply_url, {"body": "Thanks!"}, format="json")
    assert res.status_code == status.HTTP_201_CREATED
    assert res.data["author_name"] == "Sam Student"
    assert res.data["author_role"] == "student"

    res = teacher_client.get(threads_url)
    assert res.status_code == status.HTTP_200_OK
    assert res.data[0]["reply_count"] == 1
    assert res.data[0]["replies"][0]["body"] == "Thanks!"

    assert DiscussionThread.objects.count() == 1
    assert DiscussionReply.objects.count() == 1


@pytest.mark.django_db
def test_non_enrolled_student_cannot_access_discussions(discussion_setup):
    org = discussion_setup["org"]
    course = discussion_setup["course"]
    threads_url = _threads_url(org, course)

    teacher_client = APIClient()
    teacher_client.force_authenticate(discussion_setup["teacher"])
    thread_id = teacher_client.post(
        threads_url, {"title": "Welcome", "body": "Ask questions here."}, format="json"
    ).data["id"]

    outsider_client = APIClient()
    outsider_client.force_authenticate(discussion_setup["outsider"])
    assert outsider_client.get(threads_url).status_code == status.HTTP_403_FORBIDDEN
    res = outsider_client.post(threads_url, {"title": "Hi", "body": "Let me in."}, format="json")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    res = outsider_client.post(f"{threads_url}{thread_id}/replies/", {"body": "Hello"}, format="json")
    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_discussion_requires_title_and_body(discussion_setup):
    org = discussion_setup["org"]
    course = discussion_setup["course"]
    threads_url = _threads_url(org, course)

    client = APIClient()
    client.force_authenticate(discussion_setup["teacher"])
    res = client.post(threads_url, {"title": "  ", "body": ""}, format="json")
    assert res.status_code == status.HTTP_400_BAD_REQUEST

