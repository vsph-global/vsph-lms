# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Actual API/JWT role matrix, synthetic recipients and mocked Resend HTTP."""
from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import InviteToken, User
from curriculum.models import Course
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from rbac.models import Role, UserRole


pytestmark = pytest.mark.django_db(transaction=True)
PW = "Synthetic-operator-71!Passphrase"
NEW = " Synthetic-learner-83!Passphrase "


@pytest.fixture
def mail(settings):
    settings.LMS_EMAIL_DISABLED = False
    settings.LMS_EMAIL_PROVIDER = "resend"
    settings.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = True
    settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = frozenset()
    settings.RESEND_API_KEY = "re_fixture_no_external_send"
    settings.DEFAULT_FROM_EMAIL = "noreply@vsph.in"
    settings.FRONTEND_URL = "https://app.vsph.in"
    with patch("lms_core.email_utils.requests.post") as send:
        response = Mock(status_code=200)
        response.json.return_value = {"id": str(uuid4())}
        send.return_value = response
        yield send


@pytest.fixture
def world(mail):
    roles = {name: Role.objects.get_or_create(name=name)[0] for name in ("superadmin", "org_admin", "teacher", "student")}
    org = Organization.objects.create(name="Synthetic Org", contact_email="office@synthetic.test")
    foreign = Organization.objects.create(name="Other Tenant")
    actors = {name: User.objects.create_superuser(email=f"{name}@synthetic.test", password=PW)
              for name in ("primary", "secondary")}
    for name in ("org_admin", "teacher", "student"):
        user = User.objects.create_user(email=f"{name.replace('_', '-')}@synthetic.test", password=PW)
        OrganizationMember.objects.create(organization=org, user=user, role=roles[name])
        actors[name] = user
    today = timezone.localdate()
    batch = Batch.objects.create(name="Active", organization=org, start_date=today-timedelta(days=1),
                                 end_date=today+timedelta(days=30))
    course = Course.objects.create(organization=org, title="Course", status="Published")
    batch.courses.add(course)
    return roles, org, foreign, actors, batch, course


def login(email, password=PW):
    result = APIClient().post(reverse("login"), {"email": email, "password": password}, format="json")
    return result


def authenticated(actor):
    # Use genuine password authentication, never force_authenticate for matrix.
    result = login(actor.email)
    assert result.status_code == 200, result.data
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + result.data["access"])
    return client


def payload(roles, org, role, email):
    data = {"email": email, "first_name": "New", "last_name": "Account", "role_id": roles[role].pk}
    if role != "superadmin":
        data["organization_id"] = org.pk
    return data


def get_token(send, target, actor, organization):
    arguments = send.call_args.kwargs["json"]
    assert arguments["to"] == [target.email]
    assert arguments["from"] == "noreply@vsph.in"
    assert target.email != actor.email
    assert PW not in arguments["text"] + arguments["html"]
    link = next(word for word in arguments["text"].split() if word.startswith("https://"))
    parsed = urlsplit(link)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ("https", "app.vsph.in", "/lms/reset-password")
    token = parse_qs(parsed.query)["token"][0]
    invite = InviteToken.objects.get(user=target, token=token, is_used=False, is_revoked=False)
    assert invite.created_by_id == actor.pk
    assert invite.organization_id == getattr(organization, "pk", None)
    return invite


def activate_and_login(target, invite, role, org):
    assert not target.is_active and not target.has_usable_password()
    assert login(target.email, NEW).status_code == 400
    anonymous = APIClient()
    result = anonymous.get(reverse("verify_invite"), {"token": invite.token})
    assert result.status_code == 200 and result.data["email"] == target.email
    result = anonymous.post(reverse("reset_password"), {"token": invite.token, "password": NEW}, format="json")
    assert result.status_code == 200, result.data
    # One-use credential and exact whitespace-preserving password.
    assert anonymous.post(reverse("accept_invite"), {"token": invite.token, "password": NEW}, format="json").status_code == 400
    target.refresh_from_db()
    assert target.is_active and target.status == User.STATUS_ACTIVE and target.check_password(NEW)
    result = login(target.email.upper(), NEW)
    assert result.status_code == 200, result.data
    assert result.data["user"]["is_superuser"] == (role == "superadmin")
    assert role in result.data["user"]["roles"]
    if role == "superadmin":
        assert not OrganizationMember.objects.filter(user=target).exists()
    else:
        assert OrganizationMember.objects.filter(user=target, organization=org, role__name=role).exists()
        assert [item["org_id"] for item in result.data["user"]["organizations"]] == [org.pk]
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + result.data["access"])
    return client


@pytest.mark.parametrize("operator", ["primary", "secondary"])
@pytest.mark.parametrize("role", ["superadmin", "org_admin", "teacher", "student"])
def test_platform_create_setup_login_all_roles_and_both_superadmins(world, mail, operator, role):
    roles, org, _, actors, *_ = world
    actor = actors[operator]
    client = authenticated(actor)
    target_email = f"New-{role}@Synthetic.test"
    result = client.post(reverse("user-list"), payload(roles, org, role, target_email), format="json")
    assert result.status_code == 201, result.data
    target = User.objects.get(email=target_email.casefold())
    assert target.is_superuser == (role == "superadmin")
    assert target.is_staff == (role == "superadmin")
    mail.assert_called_once()
    invite = get_token(mail, target, actor, org if role != "superadmin" else None)
    new_client = activate_and_login(target, invite, role, org)
    assert new_client.get(reverse("user-list")).status_code == (200 if role == "superadmin" else 403)
    if role == "superadmin":
        assert UserRole.objects.filter(user=target, role=roles["superadmin"]).count() == 1
        response = new_client.get(reverse("user-list") + "?role=superadmin")
        assert any(row["id"] == str(target.pk) for row in response.data["results"])


@pytest.mark.parametrize("kind", ["org_staff", "org_member", "org_student", "batch_student"])
def test_org_admin_creates_trainer_and_students(world, mail, kind):
    _, org, foreign, actors, batch, _ = world
    actor = actors["org_admin"]
    client = authenticated(actor)
    email = f"{kind}@synthetic.test"
    if kind == "org_staff":
        url = reverse("organization-staff-list", kwargs={"org_pk": org.pk})
        data = {"user_email": email, "role_name": "teacher", "first_name": "New",
                "batches": [batch.pk], "assigned_courses": [batch.courses.first().pk]}
        role = "teacher"
    elif kind == "org_member":
        url = reverse("organization-members-list", kwargs={"org_pk": org.pk})
        data = {"user_email": email, "role_name": "teacher"}
        role = "teacher"
    elif kind == "org_student":
        url = reverse("organization-students-list", kwargs={"org_pk": org.pk})
        data = {"email": email, "first_name": "New", "batch_ids": [batch.pk]}
        role = "student"
    else:
        url = reverse("organization-batch-students-list", kwargs={"org_pk": org.pk, "batch_pk": batch.pk})
        data = {"students": [{"email": email, "first_name": "New"}]}
        role = "student"
    result = client.post(url, data, format="json")
    assert result.status_code == 201, result.data
    target = User.objects.get(email=email)
    invite = get_token(mail, target, actor, org)
    mail.assert_called_once()
    new_client = activate_and_login(target, invite, role, org)
    assert new_client.get(reverse("organization-staff-list", kwargs={"org_pk": foreign.pk})).status_code == 403


def test_role_permission_boundaries_and_pending_superadmin_cannot_be_promoted(world, mail):
    roles, org, foreign, actors, *_ = world
    for actor_name in ("org_admin", "teacher", "student"):
        client = authenticated(actors[actor_name])
        result = client.post(reverse("user-list"), payload(roles, org, "superadmin", "target@synthetic.test"), format="json")
        assert result.status_code == 403
    actor = actors["org_admin"]
    client = authenticated(actor)
    result = client.post(reverse("organization-members-list", kwargs={"org_pk": org.pk}),
                         {"user_email": "target@synthetic.test", "role_name": "superadmin"}, format="json")
    assert result.status_code == 400
    assert client.post(reverse("organization-members-list", kwargs={"org_pk": foreign.pk}),
                       {"user_email": "target@synthetic.test", "role_name": "teacher"}, format="json").status_code == 403
    # No implicit promotion through global role bridge.
    root = APIClient()
    # This actor has already been authenticated independently in the matrix.
    root.force_authenticate(actors["primary"])
    assert root.post(reverse("userrole-list"), {"user": str(actors["student"].pk),
                     "role": roles["superadmin"].pk}, format="json").status_code == 403
    assert root.post(reverse("user-list"), {**payload(roles, org, "superadmin", "target@synthetic.test"),
                     "organization_id": org.pk}, format="json").status_code == 400
    mail.assert_not_called()


def test_password_change_only_superadmin_cannot_create(world, mail):
    roles, org, _, actors, *_ = world
    actor = actors["primary"]
    actor.must_change_password = True
    actor.save(update_fields=["must_change_password"])
    client = authenticated(actor)
    assert client.post(reverse("user-list"), payload(roles, org, "superadmin", "target@synthetic.test"),
                       format="json").status_code == 403
    mail.assert_not_called()


@pytest.mark.parametrize("kind", ["platform", "org_staff", "org_member", "org_student", "batch_student"])
def test_rejected_delivery_rolls_back_single_account_and_membership(world, mail, kind):
    roles, org, _, actors, batch, course = world
    actor = actors["primary"] if kind == "platform" else actors["org_admin"]
    client = authenticated(actor)
    email = "failed@synthetic.test"
    if kind == "platform":
        url, data = reverse("user-list"), payload(roles, org, "student", email)
    elif kind == "org_staff":
        url, data = reverse("organization-staff-list", kwargs={"org_pk": org.pk}), {
            "user_email": email, "role_name": "teacher", "first_name": "New", "batches": [batch.pk],
            "assigned_courses": [course.pk],
        }
    elif kind == "org_member":
        url, data = reverse("organization-members-list", kwargs={"org_pk": org.pk}), {"user_email": email, "role_name": "teacher"}
    elif kind == "org_student":
        url, data = reverse("organization-students-list", kwargs={"org_pk": org.pk}), {
            "email": email, "first_name": "New", "batch_ids": [batch.pk],
        }
    else:
        url, data = reverse("organization-batch-students-list", kwargs={"org_pk": org.pk, "batch_pk": batch.pk}), {
            "students": [{"email": email, "first_name": "New"}],
        }
    mail.return_value.status_code = 429
    result = client.post(url, data, format="json")
    assert result.status_code == 503, result.data
    assert not User.all_objects.filter(email=email).exists()
    assert not InviteToken.objects.filter(user__email=email).exists()
    assert mail.call_args.kwargs["json"]["to"] == [email]
    mail.return_value.status_code = 200
    result = client.post(url, data, format="json")
    assert result.status_code == 201, result.data
    target = User.objects.get(email=email)
    assert not target.has_usable_password() and target.status == User.STATUS_PENDING
    assert OrganizationMember.objects.filter(user=target, organization=org).exists()


def test_two_operators_resend_failure_keeps_prior_token_and_count(world, mail):
    roles, org, _, actors, *_ = world
    first, second = authenticated(actors["primary"]), authenticated(actors["secondary"])
    assert first.post(reverse("user-list"), payload(roles, org, "superadmin", "pending@synthetic.test"), format="json").status_code == 201
    target = User.objects.get(email="pending@synthetic.test")
    old = get_token(mail, target, actors["primary"], None)
    prior_time, prior_count = target.last_invited_at, target.reinvite_count
    url = reverse("reinvite", kwargs={"identifier": str(target.pk)})
    mail.return_value.status_code = 500
    assert second.post(url, {}, format="json").status_code == 503
    target.refresh_from_db(); old.refresh_from_db()
    assert target.last_invited_at == prior_time and target.reinvite_count == prior_count and not old.is_revoked
    mail.return_value.status_code = 200
    assert second.post(url, {}, format="json").status_code == 200
    target.refresh_from_db(); old.refresh_from_db()
    assert old.is_revoked and target.reinvite_count == prior_count + 1
    new = get_token(mail, target, actors["secondary"], None)
    assert new.token != old.token
    activate_and_login(target, new, "superadmin", org)
    assert second.post(url, {}, format="json").status_code == 400


def test_duplicates_and_inactive_users_fail_closed(world, mail):
    roles, org, _, actors, *_ = world
    client = authenticated(actors["primary"])
    assert client.post(reverse("user-list"), payload(roles, org, "student", actors["student"].email.upper()), format="json").status_code == 400
    # An existing disabled account cannot be reactivated by the invitation path.
    target = User.objects.create_user(email="disabled@synthetic.test", password=PW,
                                     is_active=False, status=User.STATUS_INACTIVE)
    assert client.post(reverse("reinvite", kwargs={"identifier": target.email}), {}, format="json").status_code == 400
    assert not InviteToken.objects.filter(user=target).exists()
    mail.assert_not_called()
    # Legacy case-distinct rows are ambiguous; neither may be silently chosen.
    User.objects.create_user(email="Case@synthetic.test", password=PW, is_superuser=True)
    User.objects.create_user(email="case@synthetic.test", password=PW, is_superuser=True)
    assert login("CASE@synthetic.test").status_code == 400
    assert client.post(reverse("user-list"), payload(roles, org, "student", "CASE@synthetic.test"), format="json").status_code == 400


def test_platform_bulk_reports_each_failed_invite_and_allows_retry(world, mail):
    roles, org, _, actors, *_ = world
    client = authenticated(actors["primary"])
    def provider(*args, **kwargs):
        result = Mock(status_code=422 if kwargs["json"]["to"] == ["two@synthetic.test"] else 200)
        result.json.return_value = {"id": str(uuid4())}
        return result
    mail.side_effect = provider
    upload = SimpleUploadedFile("users.csv", b"email,first_name,last_name\none@synthetic.test,One,Learner\ntwo@synthetic.test,Two,Learner\n", content_type="text/csv")
    result = client.post(reverse("user-bulk-upload"), {"file": upload, "role_id": roles["student"].pk, "organization_id": org.pk}, format="multipart")
    assert result.status_code == 201, result.data
    assert result.data["created_count"] == 2
    details = result.data["invitation_delivery"]
    assert details["accepted_count"] == details["failed_count"] == 1
    target = User.objects.get(email="two@synthetic.test")
    assert details["failed_users"] == [{"id": str(target.pk), "email": target.email}]
    assert not InviteToken.objects.filter(user=target).exists()
    assert not target.is_active and not target.has_usable_password()
    mail.side_effect = None
    second = authenticated(actors["secondary"])
    assert second.post(reverse("reinvite", kwargs={"identifier": str(target.pk)}), {}, format="json").status_code == 200
    invite = get_token(mail, target, actors["secondary"], org)
    activate_and_login(target, invite, "student", org)


def test_active_unusable_superadmin_can_request_reset_and_login(world, mail):
    _, _, _, _, *_ = world
    target = User.objects.create_superuser(email="active-unusable@synthetic.test", password=None)
    assert login(target.email).status_code == 400
    anonymous = APIClient()
    assert anonymous.post(reverse("forgot_password"), {"email": target.email.upper()}, format="json").status_code == 200
    mail.assert_called_once()
    args = mail.call_args.kwargs["json"]
    assert args["to"] == [target.email] and args["from"] == "noreply@vsph.in"
    url = next(word for word in args["text"].split() if word.startswith("https://"))
    token = parse_qs(urlsplit(url).query)["token"][0]
    assert anonymous.post(reverse("reset_password"), {"token": token, "password": NEW}, format="json").status_code == 200
    assert login(target.email, NEW).status_code == 200


def test_invalid_optional_org_reply_to_does_not_block_target_mail(world, mail):
    roles, org, _, actors, *_ = world
    # Simulate pre-validation legacy data; no recipient policy changes.
    Organization.all_objects.filter(pk=org.pk).update(contact_email="bad legacy reply-to")
    client = authenticated(actors["primary"])
    result = client.post(reverse("user-list"), payload(roles, org, "teacher", "teacher-new@synthetic.test"), format="json")
    assert result.status_code == 201, result.data
    message = mail.call_args.kwargs["json"]
    assert message["to"] == ["teacher-new@synthetic.test"]
    assert message["from"] == "noreply@vsph.in" and "reply_to" not in message


def test_legacy_superadmin_without_role_link_still_has_correct_login_role(world, mail):
    roles, _, _, actors, *_ = world
    actor = actors["secondary"]
    UserRole.objects.filter(user=actor, role=roles["superadmin"]).delete()
    result = login(actor.email)
    assert result.status_code == 200
    assert result.data["user"]["is_superuser"] and "superadmin" in result.data["user"]["roles"]
    assert UserRole.objects.filter(user=actor, role=roles["superadmin"]).count() == 1
    mail.assert_not_called()


def test_org_creation_with_manual_password_cannot_overwrite_existing_account(world, mail):
    _, _, _, actors, *_ = world
    client = authenticated(actors["primary"])
    url = reverse("organization-list")
    new_email = "manual-admin@synthetic.test"
    data = {"name": "Manual Admin Org", "contact_email": "office@synthetic.test",
            "org_admin_email": new_email, "org_admin_password": NEW}
    result = client.post(url, data, format="json")
    assert result.status_code == 201, result.data
    target = User.objects.get(email=new_email)
    assert target.is_active and target.must_change_password and target.check_password(NEW)
    mail.assert_not_called()
    restricted = login(new_email, NEW)
    assert restricted.status_code == 200 and restricted.data["must_change_password"]
    changer = APIClient()
    changer.credentials(HTTP_AUTHORIZATION="Bearer " + restricted.data["access"])
    replacement = "Different-local-password-852!"
    assert changer.post(reverse("change_password"), {
        "current_password": NEW, "new_password": replacement, "confirm_password": replacement,
    }, format="json").status_code == 200
    result = login(new_email, replacement)
    assert result.status_code == 200 and not result.data["must_change_password"]
    result = client.post(url, {**data, "name": "Should Not Exist",
                               "org_admin_email": actors["student"].email}, format="json")
    assert result.status_code == 400
    assert not Organization.objects.filter(name="Should Not Exist").exists()
    actors["student"].refresh_from_db()
    assert actors["student"].check_password(PW)


def test_org_creation_without_password_uses_target_invite_and_failure_rolls_back(world, mail):
    _, _, _, actors, *_ = world
    actor = actors["secondary"]
    client = authenticated(actor)
    url = reverse("organization-list")
    data = {"name": "Invited Admin Org", "contact_email": "office@synthetic.test",
            "org_admin_email": "invited-admin@synthetic.test"}
    mail.return_value.status_code = 500
    assert client.post(url, data, format="json").status_code == 503
    assert not Organization.objects.filter(name=data["name"]).exists()
    assert not User.objects.filter(email=data["org_admin_email"]).exists()
    mail.return_value.status_code = 200
    result = client.post(url, data, format="json")
    assert result.status_code == 201, result.data
    org = Organization.objects.get(name=data["name"])
    target = User.objects.get(email=data["org_admin_email"])
    invite = get_token(mail, target, actor, org)
    activate_and_login(target, invite, "org_admin", org)


def test_org_bulk_partial_delivery_is_visible_and_failed_recipient_can_retry(world, mail):
    _, org, _, actors, *_ = world
    client = authenticated(actors["org_admin"])
    def provider(*args, **kwargs):
        result = Mock(status_code=422 if kwargs["json"]["to"] == ["two@synthetic.test"] else 200)
        result.json.return_value = {"id": str(uuid4())}
        return result
    mail.side_effect = provider
    upload = SimpleUploadedFile("users.csv", b"email,first_name,last_name\none@synthetic.test,One,Learner\ntwo@synthetic.test,Two,Learner\n",
                                content_type="text/csv")
    result = client.post(reverse("organization-students-bulk-upload", kwargs={"org_pk": org.pk}),
                         {"file": upload}, format="multipart")
    assert result.status_code == 201, result.data
    assert result["X-LMS-Invite-Accepted"] == "1" and result["X-LMS-Invite-Failed"] == "1"
    assert result["X-LMS-Invite-Skipped"] == "0"
    assert len(result.data) == 2
    target = User.objects.get(email="two@synthetic.test")
    assert not InviteToken.objects.filter(user=target).exists()
    assert not target.is_active and not target.has_usable_password()
    mail.side_effect = None
    assert client.post(reverse("reinvite", kwargs={"identifier": str(target.pk)}), {}, format="json").status_code == 200
    invite = get_token(mail, target, actors["org_admin"], org)
    activate_and_login(target, invite, "student", org)


def test_pending_orphan_cannot_be_invited_or_marked_active_without_setup(world, mail):
    _, _, _, actors, *_ = world
    client = authenticated(actors["primary"])
    target = User.objects.create_user(email="orphan@synthetic.test", is_active=False, status=User.STATUS_PENDING)
    result = client.post(reverse("reinvite", kwargs={"identifier": target.email}), {}, format="json")
    assert result.status_code == 400
    assert "organization" in result.data["detail"]
    result = client.patch(reverse("user-detail", kwargs={"pk": target.pk}), {"is_active": True}, format="json")
    assert result.status_code == 400
    target.refresh_from_db()
    assert not target.is_active and not target.has_usable_password()
    mail.assert_not_called()


def test_org_directory_keeps_expired_invites_visible_for_retry(world, mail):
    roles, org, _, actors, _, _ = world
    client = authenticated(actors["org_admin"])
    for role, list_name in (("teacher", "organization-staff-list"), ("student", "organization-students-list")):
        target = User.objects.create_user(email=f"expired-{role}@synthetic.test", is_active=False,
                                          status=User.STATUS_EXPIRED)
        OrganizationMember.objects.create(organization=org, user=target, role=roles[role])
        response = client.get(reverse(list_name, kwargs={"org_pk": org.pk}))
        assert response.status_code == 200
        rows = response.data.get("results", []) if isinstance(response.data, dict) else response.data
        assert any(str(target.pk) in str(row) for row in rows)
        response = client.post(reverse("reinvite", kwargs={"identifier": str(target.pk)}), {}, format="json")
        assert response.status_code == 200, response.data
        invite = get_token(mail, target, actors["org_admin"], org)
        activate_and_login(target, invite, role, org)


def test_business_test_mailbox_is_valid_target_not_placeholder(world, mail):
    roles, org, _, actors, *_ = world
    actor = actors["primary"]
    client = authenticated(actor)
    for address in ("test@example.invalid", "test@example.com", "test@localhost", "noreply@company.com"):
        result = client.post(reverse("user-list"), payload(roles, org, "student", address), format="json")
        assert result.status_code == 400
    mail.assert_not_called()
    result = client.post(reverse("user-list"), payload(roles, org, "superadmin", "test@company.com"), format="json")
    assert result.status_code == 201, result.data
    target = User.objects.get(email="test@company.com")
    invite = get_token(mail, target, actor, None)
    activate_and_login(target, invite, "superadmin", org)
