# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Resend pilot is opt-in; tests use the real flows with fake HTTP transport."""
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
import uuid

import pytest
import requests
from django.contrib.auth import get_user_model
from django.db import connection
from django.urls import reverse
from rest_framework.test import APIClient

from lms_core.email_utils import EmailDeliveryError, render_resend_password_reset_email, send_html_email_via_ses
from lms_core.tests.test_prototype import run
from organizations.models import Organization, OrganizationMember
from rbac.models import Role

RECIPIENT = "pilot@lms.test"
API_KEY = "re_synthetic_only_never_sent"
PAYLOAD = dict(subject="Test", text_body="synthetic text", html_body="<p>synthetic</p>", recipient_list=[RECIPIENT])
ENABLE_ENV = {
    "LMS_PILOT_EMAIL_ENABLED": "1", "RESEND_API_KEY": API_KEY,
    "DOMAIN": "vsph.in", "DEFAULT_FROM_EMAIL": "noreply@vsph.in",
    "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS": RECIPIENT,
}


@pytest.fixture
def resend(settings):
    settings.LMS_EMAIL_DISABLED = False
    settings.LMS_EMAIL_PROVIDER = "resend"
    settings.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = False
    settings.RESEND_API_KEY = API_KEY
    settings.DEFAULT_FROM_EMAIL = "noreply@vsph.in"
    settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = frozenset([RECIPIENT])
    settings.FRONTEND_URL = "https://app.vsph.in"
    with patch("lms_core.email_utils.requests.post") as sender:
        sender.return_value = Mock(status_code=200)
        sender.return_value.json.return_value = {"id": str(uuid.uuid4())}
        yield sender


@pytest.mark.parametrize("key,value", [
    ("RESEND_API_KEY", ""), ("DOMAIN", "example.test"),
    ("DEFAULT_FROM_EMAIL", "wrong@vsph.in"), ("LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS", ""),
    ("LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS", "*"),
    ("LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS", "yes"),
    ("LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS", "1"),  # nonempty list conflicts
])
def test_pilot_rejects_unconfigured_email(key, value):
    result = run("import lms_core.prototype_settings", **{**ENABLE_ENV, key: value})
    assert result.returncode != 0
    assert key in result.stderr


def test_broad_delivery_requires_explicit_flag_and_empty_list():
    code = """
from lms_core import prototype_settings as profile
assert profile.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS is True
assert not profile.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS
assert profile.LMS_RESEND_ENABLED and profile.LMS_EMAIL_PROVIDER == "resend"
"""
    result = run(code, **{**ENABLE_ENV, "LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS": "1",
                          "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS": ""})
    assert result.returncode == 0, result.stderr
    for value in ("*", "example@lms.test"):
        invalid = run("import lms_core.prototype_settings", **{
            **ENABLE_ENV, "LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS": "1",
            "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS": value,
        })
        assert invalid.returncode != 0 and "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS" in invalid.stderr


def test_pilot_email_opt_in_preserves_media_and_edge():
    result = run("""
import django
django.setup()
from django.conf import settings
from django.test import RequestFactory
from django.http import HttpResponse
from lms_core.prototype import PilotBoundary, NoMediaStorage
assert not settings.LMS_EMAIL_DISABLED and settings.LMS_EMAIL_PROVIDER == 'resend'
assert settings.EMAIL_BACKEND.endswith('dummy.EmailBackend')
boundary = PilotBoundary(lambda request: HttpResponse(status=202))
factory = RequestFactory()
assert boundary(factory.post('/lms/api/auth/forgot-password/')).status_code == 404
headers={'HTTP_X_LMS_EDGE_TOKEN': settings.LMS_EDGE_TOKEN, 'HTTP_X_LMS_CLIENT_IP':'127.0.0.1'}
for path in ('/lms/api/auth/forgot-password/', '/lms/api/auth/reset-password/', '/lms/api/users/', '/lms/api/users/123/reinvite/'):
    assert boundary(factory.post(path, **headers)).status_code == 202
assert boundary(factory.post('/lms/api/users/bulk-upload/', **headers)).status_code == 503
assert boundary(factory.post('/admin/', **headers)).status_code == 404
assert settings.STORAGES['default']['BACKEND'].endswith('NoMediaStorage')
""", **ENABLE_ENV)
    assert result.returncode == 0, result.stderr


def test_resend_https_payload_idempotency_and_allowlist(resend):
    accepted = resend.return_value.json.return_value["id"]
    assert send_html_email_via_ses(**PAYLOAD) == {"MessageId": accepted}
    args, kwargs = resend.call_args
    assert args == ("https://api.resend.com/emails",)
    assert kwargs["timeout"] == (3, 5) and kwargs["allow_redirects"] is False
    assert kwargs["headers"]["Authorization"] == f"Bearer {API_KEY}"
    assert kwargs["json"] == {"from": "noreply@vsph.in", "to": [RECIPIENT], "subject": "Test",
                               "text": "synthetic text", "html": "<p>synthetic</p>"}
    key = kwargs["headers"]["Idempotency-Key"]
    send_html_email_via_ses(**PAYLOAD)
    assert key == resend.call_args.kwargs["headers"]["Idempotency-Key"]
    with pytest.raises(EmailDeliveryError):
        send_html_email_via_ses(**{**PAYLOAD, "recipient_list": ["unapproved@example.test"]})
    assert resend.call_count == 2


def test_broad_recipient_transport_accepts_valid_mailboxes_but_not_headers(resend, settings):
    settings.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = True
    settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = frozenset()
    new_recipient = "new+person@example.test"
    assert send_html_email_via_ses(**{**PAYLOAD, "recipient_list": [new_recipient]})
    assert resend.call_args.kwargs["json"]["to"] == [new_recipient]
    for recipients in ([], None, new_recipient, [None], [""], ["*"], ["x@localhost"],
                       ["Person <x@example.test>"], ["x@example.test,y@example.test"],
                       ["x@example.test\r\nBcc:y@example.test"], [" x@example.test"], ["not-an-email"],
                       [new_recipient, "invalid"]):
        with pytest.raises(EmailDeliveryError):
            send_html_email_via_ses(**{**PAYLOAD, "recipient_list": recipients})
    with pytest.raises(EmailDeliveryError):
        send_html_email_via_ses(**{**PAYLOAD, "reply_to": ["x@example.test\r\nCc:y@example.test"]})
    with pytest.raises(EmailDeliveryError):
        send_html_email_via_ses(**{**PAYLOAD, "subject": "unsafe\r\nBcc:y@example.test"})
    assert resend.call_count == 1


@pytest.mark.parametrize("code", [301, 401, 403, 429, 500])
def test_resend_errors_are_generic_no_fallback(resend, code, caplog):
    resend.return_value.status_code = code
    resend.return_value.json.return_value = {"message": "sensitive provider response"}
    with pytest.raises(EmailDeliveryError) as exc:
        send_html_email_via_ses(**PAYLOAD)
    assert str(exc.value.detail) == EmailDeliveryError.default_detail
    assert resend.call_count == 1
    assert f"provider rejected request (HTTP {code})" in caplog.text
    for secret in (API_KEY, RECIPIENT, "sensitive provider response", PAYLOAD["text_body"]):
        assert secret not in caplog.text


def test_resend_malformed_and_timeout(resend, caplog):
    resend.return_value.json.return_value = {"id": "not a provider UUID"}
    with pytest.raises(EmailDeliveryError):
        send_html_email_via_ses(**PAYLOAD)
    resend.side_effect = requests.Timeout("sensitive transport detail")
    with pytest.raises(EmailDeliveryError) as exc:
        send_html_email_via_ses(**PAYLOAD)
    assert str(exc.value.detail) == EmailDeliveryError.default_detail
    assert "provider returned malformed acknowledgement" in caplog.text
    assert "transport request failed" in caplog.text
    for secret in (API_KEY, RECIPIENT, "not a provider UUID", "sensitive transport detail", PAYLOAD["text_body"]):
        assert secret not in caplog.text


def test_resend_acceptance_log_never_exposes_message_contents(resend, caplog):
    with caplog.at_level("INFO", logger="lms_core.email_utils"):
        assert send_html_email_via_ses(**PAYLOAD)
    assert "accepted request for delivery" in caplog.text
    for secret in (API_KEY, RECIPIENT, PAYLOAD["text_body"], resend.return_value.json.return_value["id"]):
        assert secret not in caplog.text


@pytest.mark.django_db
@pytest.mark.parametrize("broad", [False, True])
def test_resend_reset_link_consumed_and_failures_uniform(resend, settings, broad):
    if broad:
        settings.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = True
        settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = frozenset()
    user = get_user_model().objects.create_user(email=RECIPIENT, password="Local-fixture-123456")
    client = APIClient()
    url = reverse("forgot_password")
    response = client.post(url, {"email": RECIPIENT}, format="json")
    assert response.status_code == 200
    payload = resend.call_args.kwargs["json"]
    assert "#001B44" in payload["html"] and "Innovation. Technology. People." in payload["html"]
    text_url = next(word for word in payload["text"].split() if word.startswith("https://"))
    parsed = urlsplit(text_url)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ("https", "app.vsph.in", "/lms/reset-password")
    token = parse_qs(parsed.query)["token"][0]
    verify = client.get(reverse("verify_invite"), {"token": token})
    assert verify.status_code == 200
    updated = client.post(reverse("reset_password"), {"token": token, "password": "New-fixture-123456"}, format="json")
    assert updated.status_code == 200
    user.refresh_from_db()
    assert user.check_password("New-fixture-123456")
    resend.return_value.status_code = 503
    failed = client.post(url, {"email": RECIPIENT}, format="json")
    count = resend.call_count
    missing = client.post(url, {"email": "missing@example.test"}, format="json")
    assert resend.call_count == count
    assert failed.status_code == missing.status_code == 200
    assert failed.data == missing.data == response.data


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("broad", [False, True])
def test_resend_invite_failure_rollback_and_retry(resend, monkeypatch, settings, broad):
    # The pilot profile requires ATOMIC_REQUESTS; exercise its transaction
    # through the real request stack while all HTTP to provider is mocked.
    monkeypatch.setitem(connection.settings_dict, "ATOMIC_REQUESTS", True)
    settings.LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = broad
    settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = (
        frozenset() if broad else frozenset([RECIPIENT, "pending@example.test"])
    )
    User = get_user_model()
    admin = User.objects.create_superuser(email="operator@example.test", password="Local-fixture-123456")
    org = Organization.objects.create(name="Synthetic Org", slug="synthetic-org")
    role, _ = Role.objects.get_or_create(name="student")
    client = APIClient()
    client.force_authenticate(admin)
    data = {"email": RECIPIENT, "first_name": "Demo", "last_name": "Learner",
            "role_id": role.id, "organization_id": org.id}
    if broad:
        # A legitimate new recipient is allowed only through the existing
        # application policy: unauthenticated and ordinary users cannot invite.
        client.force_authenticate(user=None)
        assert client.post(reverse("user-list"), data, format="json").status_code == 401
        ordinary = User.objects.create_user(email="ordinary@example.test", password="Local-fixture-123456")
        client.force_authenticate(ordinary)
        assert client.post(reverse("user-list"), data, format="json").status_code == 403
        assert not User.all_objects.filter(email=RECIPIENT).exists()
        assert resend.call_count == 0
        client.force_authenticate(admin)
    else:
        unapproved = "not-approved@lms.test"
        denied = client.post(reverse("user-list"), {**data, "email": unapproved}, format="json")
        assert denied.status_code == 503
        assert not User.all_objects.filter(email=unapproved).exists()
        assert resend.call_count == 0
    resend.return_value.status_code = 429
    failed = client.post(reverse("user-list"), data, format="json")
    assert failed.status_code == 503, failed.data
    assert not User.all_objects.filter(email=RECIPIENT).exists()
    resend.return_value.status_code = 200
    accepted = client.post(reverse("user-list"), data, format="json")
    assert accepted.status_code == 201
    user = User.objects.get(email=RECIPIENT)
    assert not user.is_active and not user.has_usable_password()
    assert user.status == User.STATUS_PENDING and not user.must_change_password
    assert OrganizationMember.objects.filter(user=user, organization=org).exists()
    from accounts.models import InviteToken
    invitation = InviteToken.objects.get(user=user, is_revoked=False, is_used=False)
    payload = resend.call_args.kwargs["json"]
    assert payload["to"] == [RECIPIENT]
    assert payload["from"] == "noreply@vsph.in"
    assert "Temporary Password" not in payload["text"] + payload["html"]
    assert 'src="https://app.vsph.in/lms/branding/vsph-logo-email.png"' in payload["html"]
    text_url = next(word for word in payload["text"].split() if word.startswith("https://"))
    parsed = urlsplit(text_url)
    assert (parsed.scheme, parsed.netloc, parsed.path) == ("https", "app.vsph.in", "/lms/reset-password")
    assert parse_qs(parsed.query)["token"] == [invitation.token]
    assert invitation.organization == org and invitation.created_by == admin

    # Reissuing the same account setup link invalidates its predecessor;
    # the new one activates exactly the existing pending account.
    replaced = client.post(reverse("reinvite", kwargs={"identifier": str(user.pk)}), format="json")
    assert replaced.status_code == 200
    invitation.refresh_from_db()
    assert invitation.is_revoked and not invitation.is_used
    new_invitation = InviteToken.objects.get(user=user, is_revoked=False, is_used=False)
    assert new_invitation.token != invitation.token
    anon = APIClient()
    password = "Synthetic-LMS-setup-987!"
    rejected = anon.post(reverse("reset_password"), {"token": invitation.token, "password": password}, format="json")
    assert rejected.status_code == 400
    setup = anon.post(reverse("reset_password"), {"token": new_invitation.token, "password": password}, format="json")
    assert setup.status_code == 200
    user.refresh_from_db()
    new_invitation.refresh_from_db()
    assert user.is_active and user.check_password(password) and not user.must_change_password
    assert new_invitation.is_used and new_invitation.is_revoked
    assert anon.post(reverse("login"), {"email": RECIPIENT, "password": password}, format="json").status_code == 200

    pending = User.objects.create_user(
        email="pending@example.test", is_active=False, status=User.STATUS_PENDING
    )
    OrganizationMember.objects.create(organization=org, user=pending, role=role)
    from django.utils import timezone
    from datetime import timedelta
    token_id = InviteToken.objects.create(
        user=pending, token="existing-invite", expires_at=timezone.now() + timedelta(days=7)
    ).pk
    old_count = pending.reinvite_count
    resend.return_value.status_code = 503
    failed_reinvite = client.post(reverse("reinvite", kwargs={"identifier": str(pending.pk)}), format="json")
    assert failed_reinvite.status_code == 503
    pending.refresh_from_db()
    assert pending.reinvite_count == old_count
    assert InviteToken.objects.filter(pk=token_id, is_revoked=False).exists()


def test_crm_branded_reset_template_escapes_values_and_restricts_url():
    link = "https://app.vsph.in/lms/reset-password?token=fake&other=synthetic"
    result = render_resend_password_reset_email(
        recipient_email="<img onerror=example>", organization_name="<script>example</script>", reset_link=link
    )
    assert "&lt;img onerror=" in result and "&lt;script&gt;" in result
    assert "<script>" not in result and "token=fake&amp;other=synthetic" in result
    assert 'src="https://app.vsph.in/lms/branding/vsph-logo-email.png"' in result and "#00255A" in result
    assert 'src="https://app.vsph.in/vsph-logo-email.png"' not in result
    for wrong in ("http://app.vsph.in/lms/reset-password?token=bad", "javascript:bad",
                  "https://external.example/lms/reset-password?token=bad", "https://app.vsph.in/other?token=bad"):
        with pytest.raises(ValueError):
            render_resend_password_reset_email(recipient_email=RECIPIENT, organization_name="LMS", reset_link=wrong)


@pytest.mark.django_db
@pytest.mark.parametrize("disabled,backend", [
    (True, "django.core.mail.backends.locmem.EmailBackend"),
    (False, "django.core.mail.backends.console.EmailBackend"),
    (False, "django.core.mail.backends.dummy.EmailBackend"),
])
def test_setup_link_never_uses_disabled_console_or_dummy_delivery(settings, disabled, backend, capsys):
    from accounts.models import InviteToken

    settings.LMS_EMAIL_DISABLED = disabled
    settings.LMS_EMAIL_PROVIDER = ""
    settings.EMAIL_BACKEND = backend
    admin = get_user_model().objects.create_superuser(email="operator@example.test", password="Local-fixture-123456")
    org = Organization.objects.create(name="Synthetic Org", slug="synthetic-org")
    role, _ = Role.objects.get_or_create(name="student")
    client = APIClient()
    client.force_authenticate(admin)
    with patch("accounts.views.send_html_email_via_ses") as sender:
        response = client.post(reverse("user-list"), {
            "email": RECIPIENT, "first_name": "Demo", "last_name": "Learner",
            "role_id": role.id, "organization_id": org.id,
        }, format="json")
    assert response.status_code == 503
    assert not get_user_model().all_objects.filter(email=RECIPIENT).exists()
    assert not InviteToken.objects.filter(user__email=RECIPIENT).exists()
    sender.assert_not_called()
    capture = capsys.readouterr()
    assert "token=" not in capture.out + capture.err
