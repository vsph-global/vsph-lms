# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import Course, Module, Node, Task, TaskSubmission
from organizations.models import Organization, OrganizationMember
from rbac.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def submission_scope():
    org = Organization.objects.create(name="Home School", slug="home-school")
    foreign_org = Organization.objects.create(name="Other School", slug="other-school")
    teacher_role, _ = Role.objects.get_or_create(name="teacher")
    admin_role, _ = Role.objects.get_or_create(name="org_admin")
    student_role, _ = Role.objects.get_or_create(name="student")
    members = {}
    for name, tenant, role in [
        ("assigned", org, teacher_role),
        ("unassigned", org, teacher_role),
        ("admin", org, admin_role),
        ("foreign", foreign_org, teacher_role),
        ("student", org, student_role),
    ]:
        user = User.objects.create_user(email=f"{name}@scope.test")
        members[name] = OrganizationMember.objects.create(user=user, organization=tenant, role=role)

    course = Course.objects.create(organization=org, title="Course", status="Published")
    course.teachers.add(members["assigned"])
    module = Module.objects.create(course=course, title="Module")
    node = Node.objects.create(module=module, title="Node")
    task = Task.objects.create(node=node, title="Task")
    submission = TaskSubmission.objects.create(
        task=task, student=members["student"], payload={"paragraph": "Answer"}
    )
    return org, course, members, submission, f"/lms/api/nodes/{node.pk}/task/all-submissions/"


@pytest.mark.parametrize(
    "role,expected_status",
    [("assigned", 200), ("admin", 200), ("unassigned", 403), ("foreign", 403), ("student", 403)],
)
def test_list_requires_course_assignment(submission_scope, role, expected_status):
    _, _, members, submission, url = submission_scope
    client = APIClient()
    client.force_authenticate(members[role].user)
    response = client.get(url)

    assert response.status_code == expected_status
    if expected_status == 200:
        assert [row["id"] for row in response.data] == [submission.pk]


@pytest.mark.parametrize("state", ["inactive_membership", "inactive_organization", "archived_course"])
def test_assigned_teacher_cannot_list_when_access_is_inactive(submission_scope, state):
    org, course, members, _, url = submission_scope
    if state == "inactive_membership":
        OrganizationMember.objects.filter(pk=members["assigned"].pk).update(is_active=False)
    elif state == "inactive_organization":
        Organization.objects.filter(pk=org.pk).update(is_active=False)
    else:
        Course.objects.filter(pk=course.pk).update(status="Archived")

    client = APIClient()
    client.force_authenticate(members["assigned"].user)
    assert client.get(url).status_code == 403
    if state == "archived_course":
        client.force_authenticate(members["admin"].user)
        assert client.get(url).status_code == 200



def test_existing_cross_tenant_row_is_not_exposed(submission_scope):
    _, _, members, submission, url = submission_scope
    # Simulate a historical bad row written before the tenant guard.
    TaskSubmission.all_objects.create(
        task=submission.task, student=members["foreign"], payload={"paragraph": "Private"}
    )
    client = APIClient()
    client.force_authenticate(members["admin"].user)
    response = client.get(url)
    assert response.status_code == 200
    assert [row["id"] for row in response.data] == [submission.pk]


def test_deleted_parent_course_is_not_exposed(submission_scope):
    _, course, members, _, url = submission_scope
    Course.objects.filter(pk=course.pk).delete()
    client = APIClient()
    client.force_authenticate(members["admin"].user)
    assert client.get(url).status_code == 404

