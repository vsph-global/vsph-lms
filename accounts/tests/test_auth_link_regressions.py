# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Regression tests for credential-link and JWT lifecycle boundaries."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import re

import pytest
from django.core.signing import TimestampSigner
from django.db import close_old_connections
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import InviteToken, User
from accounts.views import _send_invite_link
from organizations.models import Organization, OrganizationMember
from rbac.models import Role


pytestmark = pytest.mark.django_db
INITIAL_PASSWORD = "LocalInitialPassword123!"
NEW_PASSWORD = "LocalNewPassword456!"
OTHER_PASSWORD = "LocalOtherPassword789!"
FRESH_LINK_MESSAGE = "This link is no longer valid. Please request a fresh link."
GENERIC_RESET_MESSAGE = "If an account with that email exists, a password reset link has been sent."


def _email_token(send):
    """Read the actual URL that an email client would follow; no token-format assumptions."""
    text = send.call_args.kwargs["text_body"]
    match = re.search(r"\S+\?token=\S+", text)
    assert match is not None, "credential email must carry a link"
    return parse_qs(urlsplit(match.group()).query)["token"][0]


def _issue_recovery(user):
    with patch("accounts.views.send_html_email_via_ses") as send:
        response = APIClient().post(reverse("forgot_password"), {"email": user.email}, format="json")
    assert response.status_code == 200
    assert response.data["detail"] == GENERIC_RESET_MESSAGE
    send.assert_called_once()
    return _email_token(send)


def _issue_invite(user, organization=None):
    with patch("accounts.views.send_html_email_via_ses") as send:
        _send_invite_link(user.email, organization=organization)
    send.assert_called_once()
    token = _email_token(send)
    invite = InviteToken.objects.get(user=user, is_revoked=False)
    assert token == invite.token
    return token, invite


def _tracked_legacy_invite(user, *, token=None, expired=False, revoked=False):
    token = token or TimestampSigner().sign(user.email)
    row = InviteToken.objects.create(
        user=user,
        token=token,
        expires_at=timezone.now() + timedelta(days=-1 if expired else 7),
        is_revoked=revoked,
    )
    return token, row


def _pending(email):
    return User.objects.create_user(
        email=email, password=INITIAL_PASSWORD, is_active=False, status=User.STATUS_PENDING
    )


def _active_membership(user, org=None):
    if org is None:
        org = Organization.objects.create(name="Active QA Org", slug="active-qa-org", contact_email="admin@qa.test")
    role, _ = Role.objects.get_or_create(name="student")
    OrganizationMember.objects.create(organization=org, user=user, role=role, is_active=True)
    return org


def _submit(endpoint, token, password=NEW_PASSWORD, **headers):
    return APIClient().post(
        reverse(endpoint), {"token": token, "password": password}, format="json", **headers
    )


def _assert_no_jwt(response):
    assert "access" not in response.data and "refresh" not in response.data


def test_emailed_recovery_link_is_read_only_to_verify_and_single_use_to_reset():
    user = User.objects.create_user(email="learner-training@qa.test", password=INITIAL_PASSWORD)
    token = _issue_recovery(user)
    original = user.password
    before = OutstandingToken.objects.filter(user=user).count()
    for _ in range(2):
        verified = APIClient().get(reverse("verify_invite"), {"token": token})
        assert verified.status_code == 200
        assert verified.data["email"] == user.email
        assert verified.data["is_valid"] is True
    user.refresh_from_db()
    assert user.password == original
    assert OutstandingToken.objects.filter(user=user).count() == before

    accepted = _submit("reset_password", token)
    assert accepted.status_code == 200, accepted.data
    assert "access" in accepted.data and "refresh" in accepted.data
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    after = OutstandingToken.objects.filter(user=user).count()

    replay = _submit("reset_password", token, OTHER_PASSWORD)
    assert replay.status_code == 400
    _assert_no_jwt(replay)
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    assert OutstandingToken.objects.filter(user=user).count() == after
    assert APIClient().get(reverse("verify_invite"), {"token": token}).status_code == 400


def test_recovery_link_cannot_be_consumed_on_invite_endpoint():
    user = User.objects.create_user(email="recovery-purpose@qa.test", password=INITIAL_PASSWORD)
    token = _issue_recovery(user)
    before = OutstandingToken.objects.filter(user=user).count()
    denied = _submit("accept_invite", token)
    assert denied.status_code == 400
    _assert_no_jwt(denied)
    user.refresh_from_db()
    assert user.check_password(INITIAL_PASSWORD)
    assert OutstandingToken.objects.filter(user=user).count() == before

    assert _submit("reset_password", token).status_code == 200
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


def test_recovery_email_for_plus_address_produces_working_link():
    user = User.objects.create_user(email="learner+training@qa.test", password=INITIAL_PASSWORD)
    token = _issue_recovery(user)
    assert APIClient().get(reverse("verify_invite"), {"token": token}).status_code == 200
    assert _submit("reset_password", token).status_code == 200
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


def test_emailed_invite_for_plus_address_remains_valid_in_shared_reset_flow_once():
    user = _pending("invite+training@qa.test")
    token, invite = _issue_invite(user)
    verified = APIClient().get(reverse("verify_invite"), {"token": token})
    assert verified.status_code == 200, verified.data
    invite.refresh_from_db()
    assert not invite.is_used and not invite.is_revoked

    accepted = _submit("reset_password", token)
    assert accepted.status_code == 200, accepted.data
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.is_active and user.status == User.STATUS_ACTIVE
    assert user.check_password(NEW_PASSWORD)
    assert invite.is_used and invite.is_revoked

    denied = _submit("accept_invite", token, OTHER_PASSWORD)
    assert denied.status_code == 400
    _assert_no_jwt(denied)
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


def test_unexpected_jwt_issuance_failure_rolls_back_invite_consumption():
    user = _pending("invite-rollback@qa.test")
    token, invite = _tracked_legacy_invite(user)
    original_hash = user.password
    issue_token = RefreshToken.for_user

    def fail_during_issuance(account):
        # The credential updates and real outstanding-token insert happen
        # before the synthetic failure; all must roll back together.
        account.refresh_from_db()
        invite.refresh_from_db()
        assert account.is_active and account.status == User.STATUS_ACTIVE
        assert account.check_password(NEW_PASSWORD)
        assert invite.is_used and invite.is_revoked
        issue_token(account)
        assert OutstandingToken.objects.filter(user=account).exists()
        raise RuntimeError("synthetic JWT issuance failure")

    with patch("accounts.views.RefreshToken.for_user", side_effect=fail_during_issuance) as issue:
        with pytest.raises(RuntimeError, match="synthetic JWT issuance failure"):
            _submit("accept_invite", token)
    issue.assert_called_once()

    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.password == original_hash
    assert not user.is_active and user.status == User.STATUS_PENDING
    assert not invite.is_used and not invite.is_revoked
    assert not OutstandingToken.objects.filter(user=user).exists()

    # The still-valid invitation can be consumed after the failure clears.
    assert _submit("accept_invite", token).status_code == 200


@pytest.mark.parametrize("endpoint", ["accept_invite", "reset_password"])
@pytest.mark.parametrize("org_state", ["inactive", "deleted"])
def test_denied_unavailable_org_invite_does_not_mutate_account_token_or_jwt(endpoint, org_state):
    user = _pending(f"blocked-{endpoint}@qa.test")
    org = Organization.objects.create(
        name="Closed QA Org", slug=f"closed-{endpoint.replace('_', '-')}",
        contact_email="administrator@qa.test",
        is_active=(org_state == "deleted"), is_deleted=(org_state == "deleted")
    )
    role, _ = Role.objects.get_or_create(name="student")
    OrganizationMember.objects.create(organization=org, user=user, role=role, is_active=True)
    token, invite = _tracked_legacy_invite(user)
    original_hash = user.password
    before_tokens = OutstandingToken.objects.filter(user=user).count()

    response = _submit(endpoint, token)
    assert response.status_code == 403, response.data
    _assert_no_jwt(response)
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.password == original_hash
    assert not user.is_active and user.status == User.STATUS_PENDING
    assert not invite.is_used and not invite.is_revoked
    assert OutstandingToken.objects.filter(user=user).count() == before_tokens


@pytest.mark.parametrize("endpoint", ["accept_invite", "reset_password"])
def test_expired_db_invite_is_denied_even_with_fresh_signature(endpoint):
    user = _pending(f"expired-{endpoint}@qa.test")
    token, invite = _tracked_legacy_invite(user, expired=True)
    verified = APIClient().get(reverse("verify_invite"), {"token": token})
    assert verified.status_code == 400
    response = _submit(endpoint, token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.check_password(INITIAL_PASSWORD)
    assert not user.is_active and user.status == User.STATUS_PENDING
    assert not invite.is_used and not invite.is_revoked


def test_old_expired_invite_cannot_change_fresh_reinvite_state():
    user = _pending("fresh-invite@qa.test")
    with patch("django.core.signing.time.time", return_value=0):
        old_token = TimestampSigner().sign(f"{user.email}:old")
    _, old_invite = _tracked_legacy_invite(user, token=old_token, expired=True, revoked=True)
    current_token, current_invite = _issue_invite(user)
    user.refresh_from_db()
    current_status = user.status
    assert current_status in (User.STATUS_PENDING, User.STATUS_REINVITED)

    denied = APIClient().get(reverse("verify_invite"), {"token": old_token})
    assert denied.status_code == 400
    denied_post = _submit("accept_invite", old_token)
    assert denied_post.status_code == 400
    user.refresh_from_db()
    old_invite.refresh_from_db()
    current_invite.refresh_from_db()
    assert user.status == current_status and not user.is_active
    assert old_invite.is_revoked and not current_invite.is_revoked
    assert not current_invite.is_used
    assert _submit("accept_invite", current_token).status_code == 200


def test_recovery_link_older_than_seven_days_is_rejected_without_mutation():
    user = User.objects.create_user(email="expired-reset@qa.test", password=INITIAL_PASSWORD)
    with patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=datetime.now() - timedelta(days=8)):
        token = _issue_recovery(user)
    assert APIClient().get(reverse("verify_invite"), {"token": token}).status_code == 400
    response = _submit("reset_password", token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    user.refresh_from_db()
    assert user.check_password(INITIAL_PASSWORD)
    assert not OutstandingToken.objects.filter(user=user).exists()


def test_recovery_link_six_days_old_remains_valid_with_seven_day_contract():
    user = User.objects.create_user(email="six-day-reset@qa.test", password=INITIAL_PASSWORD)
    with patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=datetime.now() - timedelta(days=6)):
        token = _issue_recovery(user)
    assert APIClient().get(reverse("verify_invite"), {"token": token}).status_code == 200
    assert _submit("reset_password", token).status_code == 200
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


def test_tracked_invite_does_not_authenticate_different_signed_email():
    owner = _pending("token-owner@qa.test")
    other = _pending("signed-other@qa.test")
    token, invite = _tracked_legacy_invite(owner, token=TimestampSigner().sign(other.email))
    response = _submit("accept_invite", token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    owner.refresh_from_db()
    other.refresh_from_db()
    invite.refresh_from_db()
    assert not owner.is_active and not other.is_active
    assert not invite.is_used and not invite.is_revoked
    assert owner.check_password(INITIAL_PASSWORD) and other.check_password(INITIAL_PASSWORD)


def test_ambiguous_case_insensitive_email_does_not_send_password_reset():
    User.objects.create_user(email="Ambiguous@qa.test", password=INITIAL_PASSWORD)
    User.objects.create_user(email="ambiguous@qa.test", password=INITIAL_PASSWORD)
    with patch("accounts.views.send_html_email_via_ses") as send:
        response = APIClient().post(reverse("forgot_password"), {"email": "ambiguous@qa.test"}, format="json")
    assert response.status_code == 200
    assert response.data["detail"] == GENERIC_RESET_MESSAGE
    send.assert_not_called()


def test_tracked_invite_email_starting_with_reset_prefix_still_activates_user():
    user = _pending("reset-v1.student@qa.test")
    token, invite = _tracked_legacy_invite(user)
    response = _submit("accept_invite", token)
    assert response.status_code == 200, response.data
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.is_active and user.check_password(NEW_PASSWORD)
    assert invite.is_used and invite.is_revoked


def test_deleted_accounts_recovery_link_cannot_reset_replacement_with_same_email():
    old = User.objects.create_user(email="replacement@qa.test", password=INITIAL_PASSWORD)
    token = _issue_recovery(old)
    old.delete()
    replacement = User.objects.create_user(email=old.email, password=OTHER_PASSWORD)
    before_tokens = OutstandingToken.objects.filter(user=replacement).count()
    response = _submit("reset_password", token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    replacement.refresh_from_db()
    assert replacement.check_password(OTHER_PASSWORD)
    assert OutstandingToken.objects.filter(user=replacement).count() == before_tokens


def test_tracked_invite_is_bound_to_original_account_not_recreated_email():
    original = _pending("recreated-invite@qa.test")
    token, invite = _tracked_legacy_invite(original)
    original.delete()
    replacement = _pending(original.email)
    response = _submit("accept_invite", token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    replacement.refresh_from_db()
    invite.refresh_from_db()
    assert not replacement.is_active and replacement.status == User.STATUS_PENDING
    assert replacement.check_password(INITIAL_PASSWORD)
    assert not invite.is_used


@pytest.mark.parametrize("endpoint", ["accept_invite", "reset_password", "verify_invite"])
def test_untracked_signed_link_for_existing_account_requires_fresh_link(endpoint):
    user = _pending(f"untracked-{endpoint}@qa.test")
    token = TimestampSigner().sign(user.email)
    if endpoint == "verify_invite":
        response = APIClient().get(reverse(endpoint), {"token": token})
    else:
        response = _submit(endpoint, token)
    assert response.status_code == 400
    assert response.data["detail"] == FRESH_LINK_MESSAGE
    user.refresh_from_db()
    assert not user.is_active
    assert user.check_password(INITIAL_PASSWORD)


def test_active_user_in_soft_deleted_org_is_denied_login_before_jwt_issue():
    org = Organization.objects.create(
        name="Deleted QA Org", slug="deleted-qa-org", contact_email="admin@qa.test",
        is_active=True, is_deleted=True
    )
    user = User.objects.create_user(email="deleted-org-login@qa.test", password=INITIAL_PASSWORD)
    role, _ = Role.objects.get_or_create(name="student")
    OrganizationMember.objects.create(organization=org, user=user, role=role, is_active=True)
    original_last_login = user.last_login
    response = APIClient().post(reverse("login"), {"email": user.email, "password": INITIAL_PASSWORD}, format="json")
    assert response.status_code == 403, response.data
    _assert_no_jwt(response)
    assert not OutstandingToken.objects.filter(user=user).exists()
    user.refresh_from_db()
    assert user.last_login == original_last_login


def test_pending_invitee_cannot_bypass_invite_via_forgot_password():
    user = _pending("pending-recovery@qa.test")
    with patch("accounts.views.send_html_email_via_ses") as send:
        response = APIClient().post(reverse("forgot_password"), {"email": user.email}, format="json")
    assert response.status_code == 200
    assert response.data["detail"] == GENERIC_RESET_MESSAGE
    send.assert_not_called()


def test_unused_invite_cannot_change_password_after_account_already_activated():
    user = User.objects.create_user(email="already-active@qa.test", password=INITIAL_PASSWORD)
    token, invite = _tracked_legacy_invite(user)
    response = _submit("reset_password", token)
    assert response.status_code == 400
    _assert_no_jwt(response)
    user.refresh_from_db()
    invite.refresh_from_db()
    assert user.check_password(INITIAL_PASSWORD)
    assert not invite.is_used and not invite.is_revoked


def test_stale_bearer_does_not_prevent_valid_public_login_and_jwt_roundtrip():
    user = User.objects.create_user(email="ordinary-login@qa.test", password=INITIAL_PASSWORD)
    _active_membership(user)
    client = APIClient()
    login = client.post(
        reverse("login"), {"email": user.email, "password": INITIAL_PASSWORD}, format="json",
        HTTP_AUTHORIZATION="Bearer invalid-local-stale-token"
    )
    assert login.status_code == 200, login.data
    first_refresh = login.data["refresh"]
    refreshed = client.post(reverse("token_refresh"), {"refresh": first_refresh}, format="json")
    assert refreshed.status_code == 200, refreshed.data
    assert refreshed.data["refresh"] != first_refresh
    old = client.post(reverse("token_refresh"), {"refresh": first_refresh}, format="json")
    assert old.status_code == 401

    logout = client.post(
        reverse("logout"), {"refresh": refreshed.data["refresh"]}, format="json",
        HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}"
    )
    assert logout.status_code == 205
    after_logout = client.post(
        reverse("token_refresh"), {"refresh": refreshed.data["refresh"]}, format="json"
    )
    assert after_logout.status_code == 401


def test_logout_cannot_blacklist_another_users_refresh_token():
    requester = User.objects.create_user(email="requester@qa.test", password=INITIAL_PASSWORD)
    victim = User.objects.create_user(email="owner@qa.test", password=OTHER_PASSWORD)
    org = _active_membership(requester)
    _active_membership(victim, org)
    client = APIClient()
    own = client.post(reverse("login"), {"email": requester.email, "password": INITIAL_PASSWORD}, format="json")
    other = client.post(reverse("login"), {"email": victim.email, "password": OTHER_PASSWORD}, format="json")
    assert own.status_code == other.status_code == 200
    before = BlacklistedToken.objects.filter(token__user=victim).count()

    denied = client.post(
        reverse("logout"), {"refresh": other.data["refresh"]}, format="json",
        HTTP_AUTHORIZATION=f"Bearer {own.data['access']}"
    )
    assert denied.status_code == 400
    assert BlacklistedToken.objects.filter(token__user=victim).count() == before
    allowed = client.post(reverse("token_refresh"), {"refresh": other.data["refresh"]}, format="json")
    assert allowed.status_code == 200


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_recovery_submissions_have_only_one_success():
    user = User.objects.create_user(email="concurrent-reset@qa.test", password=INITIAL_PASSWORD)
    token = _issue_recovery(user)
    barrier = Barrier(2)

    def submit(password):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            response = _submit("reset_password", token, password)
            return response.status_code, password
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(submit, password) for password in (NEW_PASSWORD, OTHER_PASSWORD)]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(code for code, _ in results) == [200, 400], results
    winner = next(password for code, password in results if code == 200)
    user.refresh_from_db()
    assert user.check_password(winner)
    assert OutstandingToken.objects.filter(user=user).count() == 1
