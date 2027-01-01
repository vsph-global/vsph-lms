# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import Course
from curriculum.serializers import CourseSerializer
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def enrollment_setup():
    org = Organization.objects.create(name="QA Academy", contact_email="qa@academy.example")
    course = Course.objects.create(organization=org, title="Course", status="Published")
    other_course = Course.objects.create(organization=org, title="Other", status="Published")
    student_role, _ = Role.objects.get_or_create(name="student")
    admin_role, _ = Role.objects.get_or_create(name="org_admin")
    admin = User.objects.create_user(email="admin@academy.example")
    OrganizationMember.objects.create(organization=org, user=admin, role=admin_role)

    def batch(name, *, organization=org, courses=(), **fields):
        today = timezone.localdate()
        result = Batch.objects.create(
            organization=organization, name=name,
            start_date=today, end_date=today + timedelta(days=7), **fields,
        )
        result.courses.add(*courses)
        return result

    def member(name, *, organization=org, user_fields=None, **fields):
        user = User.objects.create_user(email=f"{name}@academy.example", **(user_fields or {}))
        return OrganizationMember.objects.create(
            organization=organization, user=user, role=student_role, **fields,
        )

    return org, course, other_course, admin, batch, member


def count(course):
    return CourseSerializer(course).data["student_count"]


def test_batch_enrollment_is_counted_on_course_list_and_detail(enrollment_setup):
    org, course, _, admin, batch, member = enrollment_setup
    cohort = batch("Cohort", courses=(course,))
    BatchStudent.objects.create(batch=cohort, student=member("learner"), course=None)
    client = APIClient()
    client.force_authenticate(user=admin)

    response = client.get(f"/lms/api/organizations/{org.id}/courses/")
    assert response.status_code == 200
    rows = response.data["results"] if isinstance(response.data, dict) else response.data
    assert next(row for row in rows if row["id"] == course.id)["student_count"] == 1

    response = client.get(f"/lms/api/organizations/{org.id}/courses/{course.id}/")
    assert response.status_code == 200
    assert response.data["student_count"] == 1


def test_direct_and_inherited_enrollments_are_deduplicated(enrollment_setup):
    _, course, other_course, _, batch, member = enrollment_setup
    learner = member("learner")
    inherited = batch("Inherited", courses=(course, other_course))
    direct = batch("Direct")
    repeated = batch("Repeated", courses=(course,))
    BatchStudent.objects.create(batch=inherited, student=learner)
    BatchStudent.objects.create(batch=direct, student=learner, course=course)
    BatchStudent.objects.create(batch=repeated, student=learner, course=course)
    BatchStudent.objects.create(batch=direct, student=member("direct-only"), course=course)
    BatchStudent.objects.create(batch=inherited, student=member("batch-only"))
    BatchStudent.objects.create(batch=direct, student=member("other-only"), course=other_course)

    assert count(course) == 3
    assert count(other_course) == 3


def test_inactive_or_soft_deleted_enrollments_and_identities_are_excluded(enrollment_setup):
    _, course, _, _, batch, member = enrollment_setup
    active = batch("Active", courses=(course,))
    inactive = batch("Inactive", courses=(course,), is_active=False)
    deleted = batch("Deleted", courses=(course,), is_deleted=True)
    BatchStudent.objects.create(batch=active, student=member("active"))
    BatchStudent.objects.create(batch=active, student=member("inactive-enrollment"), is_active=False)
    BatchStudent.objects.create(batch=active, student=member("deleted-enrollment"), is_deleted=True)
    BatchStudent.objects.create(batch=inactive, student=member("inactive-batch"), course=course)
    BatchStudent.objects.create(batch=deleted, student=member("deleted-batch"), course=course)
    BatchStudent.objects.create(batch=active, student=member("inactive-member", is_active=False))
    BatchStudent.objects.create(batch=active, student=member("deleted-member", is_deleted=True))
    BatchStudent.objects.create(batch=active, student=member("inactive-user", user_fields={"is_active": False}))
    BatchStudent.objects.create(batch=active, student=member("deleted-user", user_fields={"is_deleted": True}))
    assert count(course) == 1


def test_inconsistent_cross_organization_records_cannot_inflate_count(enrollment_setup):
    _, course, _, _, batch, member = enrollment_setup
    foreign_org = Organization.objects.create(name="Foreign Academy", contact_email="qa@foreign.example")
    foreign_batch = batch("Foreign", organization=foreign_org)
    local_batch = batch("Local", courses=(course,))
    local = member("local")
    foreign = member("foreign", organization=foreign_org)
    BatchStudent.objects.create(batch=local_batch, student=local)
    # Simulate historical inconsistent records bypassing normal tenant validators.
    BatchStudent.all_objects.create(batch=foreign_batch, student=foreign, course=course)
    BatchStudent.all_objects.create(
        batch=local_batch, student=member("foreign-local", organization=foreign_org), course=course,
    )
    assert count(course) == 1
