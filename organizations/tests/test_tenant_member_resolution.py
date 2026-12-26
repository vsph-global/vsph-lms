# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest

from accounts.models import User
from curriculum.models import Course, Module, Node, StudentNodeProgress
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def tenant_resources():
    first = Organization.objects.create(name="First Org", slug="first-org")
    second = Organization.objects.create(name="Second Org", slug="second-org")
    batch = Batch.objects.create(
        organization=second, name="Second Batch",
        start_date="2026-01-01", end_date="2026-12-31",
    )
    course = Course.objects.create(organization=second, title="Second Course")
    module = Module.objects.create(course=course, title="Module")
    node = Node.objects.create(module=module, title="Node")
    student_role, _ = Role.objects.get_or_create(name="student")
    teacher_role, _ = Role.objects.get_or_create(name="teacher")
    user = User.objects.create_user(email="multi-tenant@example.test")
    first_member = OrganizationMember.objects.create(
        organization=first, user=user, role=student_role
    )
    return first, second, batch, course, node, user, first_member, teacher_role


def test_legacy_user_with_resource_pk_resolves_resource_org(tenant_resources):
    first, second, batch, _, _, user, first_member, _ = tenant_resources
    enrollment = BatchStudent.objects.create(batch_id=batch.pk, student=user)

    assert enrollment.student.organization_id == second.pk
    assert enrollment.student.user_id == user.pk
    assert enrollment.student_id != first_member.uuid
    assert BatchStudent.objects.filter(student__organization_id=second.pk).get() == enrollment
    assert not BatchStudent.objects.filter(student__organization_id=first.pk).exists()
    assert OrganizationMember.objects.filter(organization=first, user=user).count() == 1
    assert OrganizationMember.objects.filter(organization=second, user=user).count() == 1


def test_legacy_user_uuid_is_resolved_by_node_id(tenant_resources):
    _, second, _, _, node, user, first_member, _ = tenant_resources

    progress, created = StudentNodeProgress.objects.get_or_create(
        student_id=user.pk,
        node_id=node.pk,
        defaults={"status": "In_Progress"},
    )
    assert created
    assert progress.student.organization_id == second.pk
    assert progress.student_id != first_member.uuid

    same, created = StudentNodeProgress.objects.get_or_create(
        student_id=progress.student_id,
        node_id=node.pk,
    )
    assert not created
    assert same.pk == progress.pk


@pytest.mark.parametrize("method", ["create", "get_or_create", "update_or_create"])
def test_no_resource_tenant_never_guesses_a_membership(tenant_resources, method):
    _, _, _, _, _, user, first_member, _ = tenant_resources
    with pytest.raises(ValueError, match="Organization context"):
        getattr(BatchStudent.objects, method)(student=user)

    assert list(OrganizationMember.objects.filter(user=user).values_list("uuid", flat=True)) == [
        first_member.uuid
    ]


def test_cross_tenant_resource_ids_fail_without_creating_membership(tenant_resources):
    first, second, batch, _, _, user, _, _ = tenant_resources
    foreign_course = Course.objects.create(organization=first, title="Foreign")
    with pytest.raises(ValueError, match="Resource relations"):
        BatchStudent.objects.create(batch_id=batch.pk, course_id=foreign_course.pk, student=user)
    assert not OrganizationMember.objects.filter(organization=second, user=user).exists()


@pytest.mark.parametrize("raw_uuid", [False, True])
def test_explicit_foreign_member_cannot_be_attached(tenant_resources, raw_uuid):
    _, second, batch, _, _, user, first_member, _ = tenant_resources
    member_kwargs = {"student_id": first_member.uuid} if raw_uuid else {"student": first_member}
    with pytest.raises(ValueError, match="same organization"):
        BatchStudent.objects.create(batch=batch, **member_kwargs)

    assert not OrganizationMember.objects.filter(organization=second, user=user).exists()
    assert not BatchStudent.objects.filter(batch=batch).exists()


def test_teacher_assignment_uses_course_tenant(tenant_resources):
    first, second, _, course, _, _, first_member, teacher_role = tenant_resources
    with pytest.raises(ValueError, match="same organization"):
        course.teachers.add(first_member)
    assert not course.teachers.exists()

    teacher = User.objects.create_user(email="teacher-tenants@example.test")
    foreign_teacher = OrganizationMember.objects.create(
        organization=first, user=teacher, role=teacher_role
    )
    course.teachers.add(teacher)
    assignment = course.teachers.all().get()
    assert assignment.organization_id == second.pk
    assert assignment.user_id == teacher.pk
    assert assignment.pk != foreign_teacher.pk
    course.teachers.remove(teacher)
    assert not course.teachers.exists()
    assert OrganizationMember.objects.filter(pk=foreign_teacher.pk).exists()



def test_conflicting_member_identifiers_are_rejected(tenant_resources):
    _, second, batch, _, _, user, first_member, _ = tenant_resources
    with pytest.raises(ValueError, match="Conflicting member identifiers"):
        BatchStudent.objects.create(batch=batch, student=user, student_id=first_member.uuid)
    assert not OrganizationMember.objects.filter(organization=second, user=user).exists()


def test_failed_teacher_assignment_is_atomic(tenant_resources):
    _, second, _, course, _, _, first_member, _ = tenant_resources
    teacher = User.objects.create_user(email="unassigned@example.test")
    with pytest.raises(ValueError, match="same organization"):
        course.teachers.add(teacher, first_member)
    assert not OrganizationMember.objects.filter(organization=second, user=teacher).exists()
    assert not course.teachers.exists()
