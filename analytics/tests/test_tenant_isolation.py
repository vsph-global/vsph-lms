# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Tenant and role regressions exercised through resolved HTTP routes."""
import datetime

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from analytics.models import DailyBatchMetrics
from accounts.models import User
from curriculum.models import Course
from organizations.models import Organization, Batch, OrganizationMember, BatchStudent
from rbac.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def dashboard():
    org = Organization.objects.create(name='Own', contact_email='own@example.com')
    other = Organization.objects.create(name='Other', contact_email='other@example.com')
    today = datetime.date.today()
    batch = Batch.objects.create(organization=org, name='Batch', start_date=today, end_date=today)
    DailyBatchMetrics.objects.create(
        batch=batch, date=today, avg_assignment_score=42, top_drop_off_node_id=3,
        students_at_risk_count=1,
    )
    return org, other, batch


def _user_in_org(org, role_name, *, active=True, user_active=True):
    user = User.objects.create_user(f'{role_name}-{org.id}@example.com', 'test')
    user.is_active = user_active
    user.save()
    role, _ = Role.objects.get_or_create(name=role_name)
    member = OrganizationMember.objects.create(user=user, organization=org, role=role, is_active=active)
    return member


def _get(org, batch, user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client.get(reverse('teacher_dashboard', args=[org.id, batch.id]))


def test_batch_analytics_rejects_mismatched_batch_parent(dashboard):
    _, other, batch = dashboard
    member = _user_in_org(other, 'org_admin')
    resp = _get(other, batch, member.user)
    assert resp.status_code == 404
    assert 'avg_assignment_score' not in resp.data


@pytest.mark.parametrize('role,assign,expected', [
    ('org_admin', None, 200),
    ('teacher', 'batch', 200),
    ('teacher', 'course', 200),
    ('teacher', 'direct-course', 200),
    ('teacher', None, 403),
    ('student', 'enrolled', 403),
])
def test_batch_analytics_staff_policy(dashboard, role, assign, expected):
    org, _, batch = dashboard
    member = _user_in_org(org, role)
    if assign == 'batch':
        member.batches.add(batch)
    elif assign in ('course', 'direct-course'):
        course = Course.objects.create(organization=org, title='Assigned')
        batch.courses.add(course)
        if assign == 'course':
            course.teachers.add(member)
        else:
            member.course = course
            member.save()
    elif assign == 'enrolled':
        BatchStudent.objects.create(batch=batch, student=member)
    resp = _get(org, batch, member.user)
    assert resp.status_code == expected
    if expected == 200:
        assert resp.data['avg_assignment_score'] == 42
    else:
        assert 'avg_assignment_score' not in resp.data


def test_batch_analytics_secondary_staff_role_is_recognized(dashboard):
    org, _, batch = dashboard
    member = _user_in_org(org, 'student')
    teacher, _ = Role.objects.get_or_create(name='teacher')
    member.roles.add(teacher)
    member.batches.add(batch)
    assert _get(org, batch, member.user).status_code == 200


@pytest.mark.parametrize('which', ['other-org', 'no-membership', 'inactive-membership', 'inactive-user', 'deleted-membership'])
def test_batch_analytics_denies_unrelated_or_inactive_caller(dashboard, which):
    org, other, batch = dashboard
    if which == 'no-membership':
        user = User.objects.create_user('outside@example.com', 'test')
    else:
        member = _user_in_org(other if which == 'other-org' else org, 'org_admin',
                              active=which != 'inactive-membership', user_active=which != 'inactive-user')
        user = member.user
        if which == 'deleted-membership':
            member.delete()
    resp = _get(org, batch, user)
    assert resp.status_code == 403
    assert 'avg_assignment_score' not in resp.data


def test_batch_analytics_requires_authentication_and_active_batch_org(dashboard):
    org, _, batch = dashboard
    assert _get(org, batch).status_code == 401
    user = User.objects.create_superuser('admin@example.com', 'test')
    assert _get(org, batch, user).status_code == 200
    Batch.objects.filter(id=batch.id).update(is_active=False)
    assert _get(org, batch, user).status_code == 404
    Batch.objects.filter(id=batch.id).update(is_active=True)
    Organization.objects.filter(id=org.id).update(is_active=False)
    assert _get(org, batch, user).status_code == 404
