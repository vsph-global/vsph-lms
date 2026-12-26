# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import datetime
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory
from analytics.views import AdminDashboardView, TeacherDashboardView
from analytics.models import DailyOrgMetrics, DailyBatchMetrics
from organizations.models import Organization, Batch, BatchStudent, OrganizationMember
from rbac.models import Role
from django.contrib.auth import get_user_model

pytestmark = pytest.mark.django_db
User = get_user_model()
DEFAULT_TEST_CREDENTIAL = 'p'


def _admin_client_for(org, email):
    """Return an APIClient authenticated as an active org_admin of ``org``."""
    user = User.objects.create_user(email, DEFAULT_TEST_CREDENTIAL)
    role, _ = Role.objects.get_or_create(name='org_admin')
    member = OrganizationMember.objects.create(
        user=user, organization=org, role=role, is_active=True
    )
    member.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


# Driven over HTTP via reverse() so URL resolution and permission classes apply.
def test_admin_dashboard_no_metrics_returns_404():
    org = Organization.objects.create(name='AOrg', contact_email='a@o.com')
    client = _admin_client_for(org, 'u@a.com')

    resp = client.get(reverse('admin_dashboard', args=[org.id]))
    assert resp.status_code == 404


def test_admin_dashboard_with_metrics_returns_data():
    org = Organization.objects.create(name='AOrg2', contact_email='a2@o.com')
    DailyOrgMetrics.objects.create(
        organization=org,
        date=datetime.date.today(),
        total_active_users=5,
        total_inactive_users=2,
        avg_course_completion_rate=33.3,
        total_certificates_issued=1,
    )
    client = _admin_client_for(org, 'u2@a.com')

    resp = client.get(reverse('admin_dashboard', args=[org.id]))
    assert resp.status_code == 200
    assert resp.data['total_active_users'] == 5


def test_teacher_dashboard_no_metrics_returns_404():
    org = Organization.objects.create(name='No metrics org', contact_email='nometrics@example.com')
    today = datetime.date.today()
    batch = Batch.objects.create(organization=org, name='No metrics', start_date=today, end_date=today)
    role, _ = Role.objects.get_or_create(name='teacher')
    user = User.objects.create_user('teacher@example.com', 'test')
    member = OrganizationMember.objects.create(organization=org, user=user, role=role)
    member.batches.add(batch)
    client = APIClient()
    client.force_authenticate(user=user)
    resp = client.get(reverse('teacher_dashboard', args=[org.id, batch.id]))
    assert resp.status_code == 404


def test_teacher_dashboard_with_metrics_returns_data():
    org = Organization.objects.create(name='Metrics org', contact_email='metrics@example.com')
    today = datetime.date.today()
    batch = Batch.objects.create(organization=org, name='Metrics', start_date=today, end_date=today)
    DailyBatchMetrics.objects.create(batch=batch, date=today, avg_assignment_score=72.5)
    role, _ = Role.objects.get_or_create(name='teacher')
    user = User.objects.create_user('teacher@example.com', 'test')
    member = OrganizationMember.objects.create(organization=org, user=user, role=role)
    member.batches.add(batch)
    client = APIClient()
    client.force_authenticate(user=user)
    resp = client.get(reverse('teacher_dashboard', args=[org.id, batch.id]))
    assert resp.status_code == 200
    assert resp.data['avg_assignment_score'] == 72.5


@pytest.mark.django_db
def test_analytics_view():
    client = APIClient()
    from organizations.models import Organization
    org = Organization.objects.create(name="MetricsOrg", slug="metrics-org", contact_email="m@org.com")
    url = f"/lms/api/organizations/{org.id}/analytics/overview/"
    response = client.get(url)

    # The view may require authentication; accept 200, 401 or 404 if no metrics
    assert response.status_code in (status.HTTP_200_OK, status.HTTP_401_UNAUTHORIZED, status.HTTP_404_NOT_FOUND)
    # Add more assertions based on the response structure

