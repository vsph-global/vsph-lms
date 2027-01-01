# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import InviteToken, User
from organizations.models import Organization, OrganizationMember
from rbac.models import Role, UserRole


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def platform(db):
    superuser = User.objects.create_superuser(email="super@lms.com", password="pw")
    org = Organization.objects.create(
        name="Platform Org", slug="platform-org", contact_email="p@org.com"
    )
    other_org = Organization.objects.create(
        name="Other Org", slug="other-org", contact_email="o@org.com"
    )
    roles = {name: Role.objects.get_or_create(name=name)[0] for name in (
        "org_admin", "teacher", "student", "superadmin"
    )}
    teacher = User.objects.create_user(
        email="teacher@lms.com", password="pw", first_name="Teach", last_name="Er"
    )
    OrganizationMember.objects.create(
        organization=org, user=teacher, role=roles["teacher"]
    )
    student = User.objects.create_user(
        email="student@lms.com", password="pw", first_name="Stu", last_name="Dent"
    )
    OrganizationMember.objects.create(
        organization=other_org, user=student, role=roles["student"]
    )
    return {
        "superuser": superuser,
        "org": org,
        "other_org": other_org,
        "roles": roles,
        "teacher": teacher,
        "student": student,
    }


@pytest.mark.django_db
def test_platform_user_directory_filters_and_permissions(platform):
    client = _client(platform["superuser"])
    res = client.get("/lms/api/users/")
    assert res.status_code == status.HTTP_200_OK
    assert res.data["count"] == 3

    res = client.get("/lms/api/users/?search=teach")
    assert [u["email"] for u in res.data["results"]] == ["teacher@lms.com"]

    res = client.get("/lms/api/users/?role=teacher")
    assert [u["email"] for u in res.data["results"]] == ["teacher@lms.com"]

    res = client.get(f"/lms/api/users/?organization={platform['other_org'].id}")
    assert [u["email"] for u in res.data["results"]] == ["student@lms.com"]

    res = client.get("/lms/api/users/?organization=not-a-number")
    assert res.data["count"] == 0

    # Global role assignments are searchable too.
    UserRole.objects.create(user=platform["student"], role=platform["roles"]["teacher"])
    res = client.get("/lms/api/users/?role=teacher")
    assert {u["email"] for u in res.data["results"]} == {
        "teacher@lms.com", "student@lms.com",
    }

    for user in (platform["teacher"], platform["student"]):
        client = _client(user)
        assert client.get("/lms/api/users/").status_code == status.HTTP_403_FORBIDDEN
        assert client.post("/lms/api/users/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert client.post(
            "/lms/api/users/bulk-upload/", {}, format="multipart"
        ).status_code == status.HTTP_403_FORBIDDEN
        assert client.delete(
            f"/lms/api/users/{platform['teacher'].id}/"
        ).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_superadmin_creates_invited_user_with_org_membership(platform, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.FRONTEND_URL = "https://app.vsph.in"
    client = _client(platform["superuser"])
    payload = {
        "email": "new.user@lms.com",
        "first_name": "New",
        "last_name": "User",
        "phone_number": "12345",
        "role_id": platform["roles"]["teacher"].id,
        "organization_id": platform["org"].id,
    }
    with patch("accounts.views.send_html_email_via_ses") as sender:
        res = client.post("/lms/api/users/", payload, format="json")
    assert res.status_code == status.HTTP_201_CREATED, res.data
    assert res.data["email"] == "new.user@lms.com"
    assert res.data["status"] == User.STATUS_PENDING
    assert not res.data["is_active"]
    assert "password" not in res.data
    user = User.objects.get(email="new.user@lms.com")
    assert not user.is_active and not user.has_usable_password()
    assert not user.must_change_password
    assert OrganizationMember.objects.filter(
        organization=platform["org"], user=user, role__name="teacher"
    ).exists()
    sender.assert_called_once()
    mail = sender.call_args.kwargs
    assert mail["recipient_list"] == [user.email]
    assert mail["organization"] == platform["org"]
    assert "Set up your LMS account" in mail["html_body"]
    assert "Temporary Password" not in mail["html_body"] + mail["text_body"]
    url = next(word for word in mail["text_body"].split() if word.startswith("https://"))
    parsed = urlsplit(url)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ("https", "app.vsph.in", "/lms/reset-password")
    token = parse_qs(parsed.query)["token"][0]
    invite = InviteToken.objects.get(user=user, is_revoked=False, is_used=False)
    assert invite.token == token and invite.created_by == platform["superuser"]
    assert invite.organization == platform["org"] and invite.attempt_number == 1
    assert invite.expires_at > timezone.now()

    # The setup link, not an administrator-generated password, activates the
    # account. Weak attempts do not consume it, and success consumes it once.
    anonymous = APIClient()
    chosen_password = "Synthetic-local-passphrase-478!"
    assert anonymous.post("/lms/api/auth/login/", {"email": user.email, "password": chosen_password}, format="json").status_code == 400
    verified = anonymous.get("/lms/api/auth/verify-invite/", {"token": token})
    assert verified.status_code == 200
    weak = anonymous.post("/lms/api/auth/reset-password/", {"token": token, "password": "12345678"}, format="json")
    assert weak.status_code == 400
    user.refresh_from_db()
    invite.refresh_from_db()
    assert not user.is_active and not user.has_usable_password() and not invite.is_used
    accepted = anonymous.post("/lms/api/auth/reset-password/", {"token": token, "password": chosen_password}, format="json")
    assert accepted.status_code == 200
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.is_active and user.status == User.STATUS_ACTIVE
    assert user.check_password(chosen_password) and not user.must_change_password
    assert invite.is_used and invite.is_revoked
    for endpoint in ("reset-password", "accept-invite"):
        assert anonymous.post(f"/lms/api/auth/{endpoint}/", {"token": token, "password": "Another-local-passphrase-579!"}, format="json").status_code == 400
    logged_in = anonymous.post("/lms/api/auth/login/", {"email": user.email, "password": chosen_password}, format="json")
    assert logged_in.status_code == 200 and "access" in logged_in.data
    assert not logged_in.data["user"]["is_superuser"]
    assert logged_in.data["user"]["roles"] == ["teacher"]
    assert [org["org_id"] for org in logged_in.data["user"]["organizations"]] == [platform["org"].id]
    assert OrganizationMember.objects.filter(organization=platform["org"], user=user, role__name="teacher").exists()

    # Cannot create superadmins or users without a valid organization.
    bad_role = {**payload, "email": "bad.role@lms.com", "role_id": platform["roles"]["superadmin"].id}
    res = client.post("/lms/api/users/", bad_role, format="json")
    assert res.status_code == status.HTTP_400_BAD_REQUEST

    missing_org = {**payload, "email": "no.org@lms.com"}
    missing_org.pop("organization_id")
    res = client.post("/lms/api/users/", missing_org, format="json")
    assert res.status_code == status.HTTP_400_BAD_REQUEST

    res = client.post(
        "/lms/api/users/", {**payload, "email": "new.user@lms.com"}, format="json"
    )
    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_superadmin_bulk_uploads_invited_users_atomically(platform):
    client = _client(platform["superuser"])
    role_id = platform["roles"]["student"].id
    org_id = platform["org"].id
    csv_content = (
        "email,first_name,last_name,phone_number\n"
        "bulk.one@lms.com,Bulk,One,12345\n"
        "bulk.two@lms.com,Bulk,Two,\n"
    )
    upload = SimpleUploadedFile(
        "users.csv", csv_content.encode("utf-8"), content_type="text/csv"
    )
    with patch("accounts.views._send_invite_link") as mock_invite:
        res = client.post(
            "/lms/api/users/bulk-upload/",
            {"file": upload, "role_id": role_id, "organization_id": org_id},
            format="multipart",
        )
    assert res.status_code == status.HTTP_201_CREATED, res.data
    assert res.data["created_count"] == 2
    for email in ("bulk.one@lms.com", "bulk.two@lms.com"):
        user = User.objects.get(email=email)
        assert user.status == User.STATUS_PENDING
        assert user.is_active is False
        assert OrganizationMember.objects.filter(
            organization=platform["org"], user=user, role__name="student"
        ).exists()
    assert mock_invite.call_count == 2

    # A single invalid row rejects the whole file without creating any user.
    bad_csv = (
        "email,first_name\n"
        "would.be.created@lms.com,Would Be\n"
        "duplicate@lms.com,First\n"
        "duplicate@lms.com,Second\n"
        "bad@example.com,Bad\n"
    )
    upload = SimpleUploadedFile(
        "bad-users.csv", bad_csv.encode("utf-8"), content_type="text/csv"
    )
    res = client.post(
        "/lms/api/users/bulk-upload/",
        {"file": upload, "role_id": role_id, "organization_id": org_id},
        format="multipart",
    )
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert len(res.data["row_errors"]) == 2
    assert not User.objects.filter(email="would.be.created@lms.com").exists()
    assert not User.objects.filter(email="bad@example.com").exists()


@pytest.mark.django_db
def test_superadmin_updates_profile_and_status(platform):
    client = _client(platform["superuser"])
    target = platform["teacher"]
    res = client.patch(
        f"/lms/api/users/{target.id}/",
        {"first_name": "Updated", "status": User.STATUS_INACTIVE},
        format="json",
    )
    assert res.status_code == status.HTTP_200_OK, res.data
    target.refresh_from_db()
    assert target.first_name == "Updated"
    assert target.status == User.STATUS_INACTIVE
    assert target.is_active is False


@pytest.mark.django_db
def test_superadmin_delete_user_soft_deletes_and_revokes_invites(platform):
    client = _client(platform["superuser"])
    target = platform["teacher"]
    InviteToken.objects.create(
        user=target,
        token="pending-token",
        expires_at=timezone.now() + timedelta(days=7),
    )
    res = client.delete(f"/lms/api/users/{target.id}/")
    assert res.status_code == status.HTTP_204_NO_CONTENT

    deleted = User.all_objects.get(pk=target.pk)
    assert deleted.is_deleted is True
    assert deleted.is_active is False
    assert deleted.status == User.STATUS_DELETED
    membership = OrganizationMember.all_objects.get(user=target)
    assert membership.is_active is False
    assert membership.is_deleted is True
    assert not InviteToken.objects.filter(user=target, is_revoked=False).exists()

    res = client.delete(f"/lms/api/users/{platform['superuser'].id}/")
    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_superadmin_reinvite_rejects_active_and_allows_pending(platform):
    client = _client(platform["superuser"])
    res = client.post(f"/lms/api/users/{platform['teacher'].email}/reinvite/")
    assert res.status_code == status.HTTP_400_BAD_REQUEST

    pending = User.objects.create_user(
        email="pending@lms.com",
        is_active=False,
        status=User.STATUS_PENDING,
    )
    OrganizationMember.objects.create(
        organization=platform["org"], user=pending, role=platform["roles"]["student"]
    )
    with patch("accounts.views._send_invite_link") as mock_invite:
        res = client.post(f"/lms/api/users/{pending.email}/reinvite/")
    assert res.status_code == status.HTTP_200_OK, res.data
    mock_invite.assert_called_once()

