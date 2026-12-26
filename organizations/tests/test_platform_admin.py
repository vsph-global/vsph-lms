# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import date
from unittest.mock import patch

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from organizations.models import AuditLog, Batch, Organization, OrganizationMember
from rbac.models import Role


@pytest.fixture
def platform(db):
    superuser = User.objects.create_superuser(email="super@test.com", password="pw")
    org_active = Organization.objects.create(
        name="Active Org", slug="active-org", code="ACT", contact_email="a@org.com"
    )
    org_inactive = Organization.objects.create(
        name="Inactive Org",
        slug="inactive-org",
        code="INA",
        contact_email="i@org.com",
        is_active=False,
    )
    org_admin_role, _ = Role.objects.get_or_create(name="org_admin")
    org_admin = User.objects.create_user(email="orgadmin@test.com", password="pw")
    OrganizationMember.objects.create(
        user=org_admin, organization=org_active, role=org_admin_role
    )
    return {
        "superuser": superuser,
        "org_active": org_active,
        "org_inactive": org_inactive,
        "org_admin": org_admin,
    }


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.mark.django_db
def test_superadmin_org_listing_create_update_delete(platform):
    client = _client(platform["superuser"])

    res = client.get("/lms/api/organizations/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 2

    res = client.get("/lms/api/organizations/?search=Inactive")
    assert res.data["count"] == 1

    with patch("organizations.serializers._send_invite_link") as mock_invite:
        res = client.post(
            "/lms/api/organizations/",
            {
                "name": "Created Org",
                "code": "CRE",
                "contact_email": "c@org.com",
                "org_admin_email": "newadmin@org.com",
            },
            format="json",
        )
    assert res.status_code == status.HTTP_201_CREATED, res.data
    mock_invite.assert_called_once()
    created = Organization.objects.get(name="Created Org")
    assert OrganizationMember.objects.filter(
        organization=created, user__email="newadmin@org.com", role__name="org_admin"
    ).exists()

    res = client.post(
        "/lms/api/organizations/",
        {"name": "Created Org", "contact_email": "c2@org.com"},
        format="json",
    )
    assert res.status_code == status.HTTP_400_BAD_REQUEST

    res = client.patch(
        f"/lms/api/organizations/{created.id}/",
        {"name": "Renamed Org", "is_active": False},
        format="json",
    )
    assert res.status_code == status.HTTP_200_OK, res.data
    created.refresh_from_db()
    assert created.name == "Renamed Org"
    assert created.is_active is False

    res = client.delete(f"/lms/api/organizations/{created.id}/")
    assert res.status_code == status.HTTP_204_NO_CONTENT
    created.refresh_from_db()
    assert created.is_deleted is True
    assert created.is_active is False
    assert not OrganizationMember.objects.filter(organization=created, is_active=True).exists()


@pytest.mark.django_db
def test_superadmin_can_set_org_admin_password_on_create(platform):
    client = _client(platform["superuser"])

    with patch("organizations.serializers._send_invite_link") as mock_invite:
        res = client.post(
            "/lms/api/organizations/",
            {
                "name": "Password Org",
                "contact_email": "p@org.com",
                "org_admin_email": "passwordadmin@org.com",
                "org_admin_password": "short",
            },
            format="json",
        )
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert not Organization.objects.filter(name="Password Org").exists()

    with patch("organizations.serializers._send_invite_link") as mock_invite:
        res = client.post(
            "/lms/api/organizations/",
            {
                "name": "Password Org",
                "contact_email": "p@org.com",
                "org_admin_email": "passwordadmin@org.com",
                "org_admin_password": "FirstTime123!",
            },
            format="json",
        )
    assert res.status_code == status.HTTP_201_CREATED, res.data
    mock_invite.assert_not_called()
    admin = User.objects.get(email="passwordadmin@org.com")
    assert admin.is_active is True
    assert admin.status == User.STATUS_ACTIVE
    assert admin.check_password("FirstTime123!")
    created = Organization.objects.get(name="Password Org")
    assert OrganizationMember.objects.filter(
        organization=created, user=admin, role__name="org_admin"
    ).exists()


@pytest.mark.django_db
def test_superadmin_org_theme_colours_update_and_validation(platform):
    client = _client(platform["superuser"])
    org = platform["org_active"]

    res = client.patch(
        f"/lms/api/organizations/{org.id}/",
        {"primary_color": "#123abc", "accent_color": "#f0a"},
        format="json",
    )
    assert res.status_code == status.HTTP_200_OK, res.data
    assert res.data["primary_color"] == "#123abc"
    assert res.data["accent_color"] == "#f0a"
    org.refresh_from_db()
    assert org.primary_color == "#123abc"
    assert org.accent_color == "#f0a"

    res = client.patch(
        f"/lms/api/organizations/{org.id}/",
        {"primary_color": "not-a-colour"},
        format="json",
    )
    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_org_admin_cannot_list_all_or_mutate_organizations(platform):
    client = _client(platform["org_admin"])
    org_active = platform["org_active"]
    org_inactive = platform["org_inactive"]

    res = client.get("/lms/api/organizations/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 1
    assert res.data["results"][0]["name"] == "Active Org"

    res = client.post(
        "/lms/api/organizations/", {"name": "Nope", "contact_email": "n@o.com"}, format="json"
    )
    assert res.status_code == status.HTTP_403_FORBIDDEN
    res = client.patch(
        f"/lms/api/organizations/{org_active.id}/", {"name": "Nope"}, format="json"
    )
    assert res.status_code == status.HTTP_403_FORBIDDEN
    res = client.delete(f"/lms/api/organizations/{org_inactive.id}/")
    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_platform_dashboard_requires_superadmin_and_returns_counts(platform):
    org_admin_client = _client(platform["org_admin"])
    res = org_admin_client.get("/lms/api/admin/dashboard/")
    assert res.status_code == status.HTTP_403_FORBIDDEN

    teacher_role, _ = Role.objects.get_or_create(name="teacher")
    student_role, _ = Role.objects.get_or_create(name="student")
    teacher = User.objects.create_user(email="t@test.com", password="pw")
    student = User.objects.create_user(email="s@test.com", password="pw")
    OrganizationMember.objects.create(
        user=teacher, organization=platform["org_active"], role=teacher_role
    )
    OrganizationMember.objects.create(
        user=student, organization=platform["org_active"], role=student_role
    )

    client = _client(platform["superuser"])
    res = client.get("/lms/api/admin/dashboard/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["total_organizations"] == 2
    assert res.data["total_active_organizations"] == 1
    assert res.data["total_new_organizations"] == 2
    assert res.data["total_users"] == 4
    assert res.data["total_org_admins"] == 1
    assert res.data["total_staff"] == 2
    assert res.data["total_students"] == 1


@pytest.mark.django_db
def test_superadmin_can_inspect_inactive_org_batches_and_students(platform):
    inactive = platform["org_inactive"]
    student_role, _ = Role.objects.get_or_create(name="student")
    student = User.objects.create_user(email="inactive-student@test.com", password="pw")
    OrganizationMember.objects.create(
        user=student, organization=inactive, role=student_role, is_active=True
    )
    Batch.objects.create(
        organization=inactive,
        name="Archived Batch",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 6, 1),
    )

    client = _client(platform["superuser"])
    res = client.get(f"/lms/api/organizations/{inactive.id}/batches/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 1
    res = client.get(f"/lms/api/organizations/{inactive.id}/students/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 1


@pytest.mark.django_db
def test_platform_audit_logs_require_superadmin_and_filter(platform):
    org = platform["org_active"]
    AuditLog.objects.create(
        organization=org,
        user=platform["org_admin"],
        user_email="orgadmin@test.com",
        action="Created",
        method="POST",
        path=f"/lms/api/organizations/{org.id}/batches/",
        status_code=201,
    )
    AuditLog.objects.create(
        organization=None,
        user=platform["superuser"],
        user_email="super@test.com",
        action="Created",
        method="POST",
        path="/lms/api/organizations/",
        status_code=201,
    )

    res = _client(platform["org_admin"]).get("/lms/api/admin/audit-logs/")
    assert res.status_code == status.HTTP_403_FORBIDDEN

    client = _client(platform["superuser"])
    res = client.get("/lms/api/admin/audit-logs/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 2
    assert {row["organization_name"] for row in res.data["results"]} == {"Active Org", "Platform"}

    res = client.get(f"/lms/api/admin/audit-logs/?organization={org.id}&search=orgadmin&method=POST")
    assert res.data["count"] == 1
    res = client.get("/lms/api/admin/audit-logs/?method=DELETE")
    assert res.data["count"] == 0

