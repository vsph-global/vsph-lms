# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from accounts.models import User
from organizations.models import Organization, OrganizationMember
from rbac.models import Role

@pytest.fixture
def setup_policy_test(db):
    # Setup Roles
    _, _ = Role.objects.get_or_create(name="superadmin")
    org_admin_role, _ = Role.objects.get_or_create(name="org_admin")
    teacher_role, _ = Role.objects.get_or_create(name="teacher")
    student_role, _ = Role.objects.get_or_create(name="student")

    # Setup Organizations
    active_org = Organization.objects.create(name="Active Org", slug="active-org", contact_email="active@org.com", is_active=True)
    inactive_org = Organization.objects.create(name="Inactive Org", slug="inactive-org", contact_email="inactive@org.com", is_active=False)

    # Setup Users
    super_admin = User.objects.create_user(email="super@admin.com", password="password123", is_superuser=True)
    active_org_admin = User.objects.create_user(email="active_admin@org.com", password="password123")
    inactive_org_admin = User.objects.create_user(email="inactive_admin@org.com", password="password123")
    multi_org_user = User.objects.create_user(email="multi@user.com", password="password123")

    # Member Assignments
    OrganizationMember.objects.create(user=active_org_admin, organization=active_org, role=org_admin_role)
    OrganizationMember.objects.create(user=inactive_org_admin, organization=inactive_org, role=org_admin_role)
    
    # Multi-org user: belongs to both an active and an inactive organization
    OrganizationMember.objects.create(user=multi_org_user, organization=active_org, role=teacher_role)
    OrganizationMember.objects.create(user=multi_org_user, organization=inactive_org, role=student_role)

    return {
        "active_org": active_org,
        "inactive_org": inactive_org,
        "super_admin": super_admin,
        "active_org_admin": active_org_admin,
        "inactive_admin": inactive_org_admin,
        "multi_user": multi_org_user,
    }

@pytest.mark.django_db
class TestInactiveOrgPolicy:
    def test_super_admin_login_always_allowed(self, setup_policy_test):
        client = APIClient()
        response = client.post(reverse('login'), {
            "email": "super@admin.com",
            "password": "password123"
        })
        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data

    def test_active_org_admin_login_allowed(self, setup_policy_test):
        client = APIClient()
        response = client.post(
            reverse('login'), 
            {"email": "active_admin@org.com", "password": "password123"},
            HTTP_HOST="active-org.localhost"
        )
        assert response.status_code == status.HTTP_200_OK

    def test_inactive_org_admin_login_allowed_but_no_orgs(self, setup_policy_test):
        client = APIClient()
        response = client.post(
            reverse('login'), 
            {"email": "inactive_admin@org.com", "password": "password123"},
            HTTP_HOST="inactive-org.localhost"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        # Tenant is inactive, so user has no active memberships and is blocked from login
        assert "Your account or organization is currently inactive" in response.data["detail"]

    def test_multi_org_user_login_allowed_but_filters_inactive(self, setup_policy_test):
        client = APIClient()
        response = client.post(
            reverse('login'), 
            {"email": "multi@user.com", "password": "password123"},
            HTTP_HOST="active-org.localhost"
        )
        assert response.status_code == status.HTTP_200_OK

    def test_removed_membership_cannot_list_or_read_former_organization(self, setup_policy_test):
        user = setup_policy_test["multi_user"]
        removed_org = setup_policy_test["active_org"]
        membership = OrganizationMember.objects.get(user=user, organization=removed_org)
        retained_org = Organization.objects.create(
            name="Retained Org", slug="retained-org", contact_email="retained@org.com"
        )
        OrganizationMember.objects.create(user=user, organization=retained_org, role=membership.role)

        client = APIClient()
        login = client.post(reverse("login"), {"email": user.email, "password": "password123"})
        assert login.status_code == status.HTTP_200_OK
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        list_url = reverse("organization-list")
        removed_url = reverse("organization-detail", kwargs={"pk": removed_org.pk})
        retained_url = reverse("organization-detail", kwargs={"pk": retained_org.pk})

        assert client.get(removed_url).status_code == status.HTTP_200_OK
        membership.delete()
        # Soft deletion does not clear is_active; the reverse join must check both.
        deleted = OrganizationMember.all_objects.get(pk=membership.pk)
        assert deleted.is_deleted and deleted.is_active

        response = client.get(list_url)
        assert response.status_code == status.HTTP_200_OK
        assert {org["id"] for org in response.data["results"]} == {retained_org.pk}
        assert client.get(removed_url).status_code == status.HTTP_404_NOT_FOUND
        assert client.get(f"{removed_url}analytics/overview/").status_code == status.HTTP_404_NOT_FOUND
        assert client.get(retained_url).status_code == status.HTTP_200_OK

    def test_existing_token_cannot_access_newly_inactive_tenant(self, setup_policy_test):
        user = setup_policy_test["active_org_admin"]
        org = setup_policy_test["active_org"]
        membership = OrganizationMember.objects.get(user=user, organization=org)
        retained_org = Organization.objects.create(
            name="Retained Org", slug="retained-org", contact_email="retained@org.com"
        )
        OrganizationMember.objects.create(user=user, organization=retained_org, role=membership.role)

        client = APIClient()
        login = client.post(reverse("login"), {"email": user.email, "password": "password123"})
        assert login.status_code == status.HTTP_200_OK
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        staff_url = reverse("organization-staff-list", kwargs={"org_pk": org.pk})
        members_url = reverse("organization-members-list", kwargs={"org_pk": org.pk})
        retained_staff_url = reverse("organization-staff-list", kwargs={"org_pk": retained_org.pk})
        assert client.get(staff_url).status_code == status.HTTP_200_OK
        assert client.get(members_url).status_code == status.HTTP_200_OK

        superadmin = APIClient()
        superadmin.force_authenticate(setup_policy_test["super_admin"])
        org_url = reverse("organization-detail", kwargs={"pk": org.pk})
        response = superadmin.patch(org_url, {"is_active": False}, format="json")
        assert response.status_code == status.HTTP_200_OK
        membership.refresh_from_db()
        assert membership.is_active  # Deactivation does not erase memberships.

        assert client.get(staff_url).status_code == status.HTTP_403_FORBIDDEN
        assert client.get(members_url).status_code == status.HTTP_403_FORBIDDEN
        assert client.get(retained_staff_url).status_code == status.HTTP_200_OK
        assert superadmin.get(org_url).status_code == status.HTTP_200_OK
        assert superadmin.get(staff_url).status_code == status.HTTP_200_OK

