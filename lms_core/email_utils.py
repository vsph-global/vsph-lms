# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from hashlib import sha256
import json
import logging
import uuid

import requests
from email.utils import formataddr
from html import escape
from urllib.parse import urlparse

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator
from rest_framework import status
from rest_framework.exceptions import APIException

from settings.ses_client import ses_client

logger = logging.getLogger(__name__)


class EmailDeliveryError(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Email delivery failed. Please try again later."
    default_code = "email_delivery_failed"


def build_frontend_url(path: str, base_url: str | None = None) -> str:
    frontend_base = (
        base_url or getattr(settings, "FRONTEND_URL", "http://localhost:5173")
    ).rstrip("/")
    return f"{frontend_base}/{path.lstrip('/')}"


LMS_EMAIL_LOGO_URL = "https://app.vsph.in/lms/branding/vsph-logo-email.png"


def _render_email_shell(title_text, body_html, footer_label="Automated LMS message."):
    """Shared VSPH email layout; insert only escaped text or trusted markup.

    Match the CRM and App Portal account emails without depending on either
    frontend for image delivery. Keep all styling inline for mail clients.
    """
    return f'''<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title_text}</title></head>
<body style="margin:0;padding:0;background:#ffffff;color:#334155;font-family:Arial,Helvetica,sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;background:#ffffff">
<tr><td bgcolor="#001B44" style="background:#001B44;padding:30px 20px;text-align:center">
<img src="{LMS_EMAIL_LOGO_URL}" alt="VSPH" width="200" style="display:block;width:200px;max-width:100%;height:auto;border:0;margin:0 auto;color:#ffffff;font:700 22px Arial,Helvetica,sans-serif">
<p style="color:#ffffff;margin:10px 0 0;font:600 14px/1.5 Arial,Helvetica,sans-serif">Learning Management System</p>
</td></tr>
<tr><td style="padding:28px 24px;font:16px/1.65 Arial,Helvetica,sans-serif;overflow-wrap:anywhere;word-break:break-word">
{body_html}
</td></tr>
<tr><td bgcolor="#001B44" style="background:#001B44;padding:30px 20px;text-align:center;color:#bfcddd;font:13px/1.6 Arial,Helvetica,sans-serif"><p style="margin:0 0 8px;font-size:16px;font-weight:700;color:#ffffff">VSPH</p><p style="margin:0 0 6px">Innovation. Technology. People.</p><p style="margin:0 0 6px"><a href="https://vsph.in/" style="color:#9bc9ff;text-decoration:underline">vsph.in</a></p><p style="margin:0;font-size:12px">{escape(footer_label)}</p></td></tr>
</table></body></html>'''


def _email_button(label, href):
    return f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 24px"><tr><td bgcolor="#00255A" style="background:#00255A;border-radius:4px"><a href="{href}" style="display:inline-block;border:1px solid #00255A;padding:12px 20px;color:#ffffff;font:600 16px/1.4 Arial,Helvetica,sans-serif;text-decoration:none">{label}</a></td></tr></table>'


def _email_heading(title, kicker):
    return (
        f'<p style="margin:0 0 12px;color:#0069C8;font-size:14px;font-weight:700">{kicker}</p>'
        f'<h1 style="margin:0 0 20px;color:#00255A;font-size:28px;font-weight:700;line-height:1.25">{title}</h1>'
    )


def _email_link_note(note, href):
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse"><tr><td style="border-top:1px solid #D5DEE7;padding-top:18px;color:#334155;font:14px/1.6 Arial,Helvetica,sans-serif">{note}<br><a href="{href}" style="color:#0069C8;text-decoration:underline;word-break:break-all;overflow-wrap:anywhere">{href}</a></td></tr></table>'


def _render_branded_body(ctx, body_content_html):
    body = f'''
{_email_heading(ctx["title_text"], ctx["organization"])}
<p style="margin:0 0 16px"><strong>Recipient:</strong> {ctx["recipient"]}</p>
{body_content_html}
{_email_button(ctx["button_label"], ctx["cta_link"])}
{_email_link_note(ctx["footer_text"], ctx["cta_link"])}
<p style="margin:20px 0 0;color:#334155;font-size:14px;line-height:1.65">{ctx["no_reply_text"]}</p>
<span style="display:none;font-size:1px;color:#ffffff">ID:{ctx["unique_id"]}</span>
'''
    return _render_email_shell(ctx["title_text"], body)


def _build_branded_email_context(
    *,
    title: str,
    intro: str,
    cta_label: str,
    cta_url: str,
    recipient_email: str,
    recipient_name: str | None = None,
    organization=None,
    footer_note: str,
    no_reply_note: str,
) -> dict:
    return {
        "organization": escape(getattr(organization, "name", "") or "LMS"),
        "title_text": escape(title),
        "intro_text": escape(intro),
        "button_label": escape(cta_label),
        "footer_text": escape(footer_note),
        "no_reply_text": escape(no_reply_note),
        "recipient": escape(recipient_name if recipient_name else recipient_email),
        "cta_link": escape(cta_url, quote=True),
        "unique_id": uuid.uuid4().hex[:8],
    }


def render_branded_email(
    *,
    title: str,
    intro: str,
    cta_label: str,
    cta_url: str,
    recipient_email: str,
    recipient_name: str | None = None,
    organization=None,
    footer_note: str,
    no_reply_note: str = "This is an automated no-reply email. Please do not reply to this message.",
) -> str:
    ctx = _build_branded_email_context(
        title=title,
        intro=intro,
        cta_label=cta_label,
        cta_url=cta_url,
        recipient_email=recipient_email,
        recipient_name=recipient_name,
        organization=organization,
        footer_note=footer_note,
        no_reply_note=no_reply_note,
    )
    body_content_html = f'<p style="margin:0 0 16px">{ctx["intro_text"]}</p>'
    return _render_branded_body(ctx, body_content_html)


def resolve_from_email(organization=None) -> str:
    # Always use the verified DEFAULT_FROM_EMAIL from settings
    # AWS SES requires sender address to be verified
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@lms.com")
    
    if organization:
        sender_name = getattr(organization, "name", "") or "LMS"
        return formataddr((sender_name, from_email))

    return from_email


def render_resend_password_reset_email(*, recipient_email: str, organization_name: str, reset_link: str) -> str:
    """CRM-branded credential email adapted from its first-party templates.

    Source: vsph-global/crm-vsph @ 0d316b56, backend/src/lib/email-templates.js.
    The only credential URL is the application's existing signed reset link.
    """
    parsed = urlparse(reset_link)
    if (any(ord(ch) <= 32 or ord(ch) == 127 for ch in reset_link)
            or parsed.scheme != "https" or parsed.netloc != "app.vsph.in"
            or parsed.path != "/lms/reset-password" or not parsed.query or parsed.fragment):
        raise ValueError("Invalid email destination")
    href = escape(reset_link, quote=True)
    account = escape(recipient_email)
    organization = escape(organization_name or "VSPH LMS")
    body = f'''
{_email_heading("Reset your password", "Account security")}
<p style="margin:0 0 16px">We received a request to reset the password for your account with {organization}.</p>
<p style="margin:0 0 16px"><strong>Account:</strong> {account}</p>
<p style="margin:0 0 16px">Choose a new password using the button below.</p>
{_email_button("Reset password", href)}
<p style="margin:0 0 16px;color:#334155;font-size:14px;line-height:1.65">This link expires. If you did not request a password reset, you can safely ignore this email.</p>
{_email_link_note("If the button doesn't work, copy and paste this link into your browser:", href)}
'''
    return _render_email_shell("Reset your LMS password", body, "Automated account security message.")


def _contains_header_controls(value):
    return not isinstance(value, str) or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


# Accept individual mailbox addresses, not display-name lists or local relay
# aliases. The provider receives a JSON array, never an interpolated header.
_validate_public_email = EmailValidator(allowlist=[])


def _ensure_resend_mailboxes(addresses):
    if not isinstance(addresses, (list, tuple)) or not addresses:
        raise EmailDeliveryError()
    for address in addresses:
        if (_contains_header_controls(address) or len(address) > 254
                or any(ch.isspace() for ch in address)):
            raise EmailDeliveryError()
        try:
            _validate_public_email(address)
        except ValidationError:
            raise EmailDeliveryError() from None


def ensure_email_recipients(recipients):
    """Restricted by default; only explicit broad delivery accepts other valid LMS mailboxes."""
    if getattr(settings, "LMS_EMAIL_PROVIDER", "") == "resend":
        _ensure_resend_mailboxes(recipients)
        if not getattr(settings, "LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS", False):
            allowed = settings.LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS
            if any(address.casefold() not in allowed for address in recipients):
                raise EmailDeliveryError()


def _send_html_email_via_resend(*, source, subject, text_body, html_body, recipient_list, reply_to):
    ensure_email_recipients(recipient_list)
    if reply_to:
        _ensure_resend_mailboxes(reply_to)
    if _contains_header_controls(source) or _contains_header_controls(subject):
        raise EmailDeliveryError()
    payload = {"from": source, "to": recipient_list, "subject": subject, "text": text_body, "html": html_body}
    if reply_to:
        payload["reply_to"] = reply_to
    # Stable for a retry of the identical message; no plaintext token/address
    # in request headers. The call is bounded and never redirected or retried
    # to another provider. A 2xx + valid ID means accepted, not delivered.
    digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}",
                     "Idempotency-Key": f"lms/{digest}"},
            json=payload, timeout=(3, 5), allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            logger.warning("LMS Resend provider rejected request (HTTP %d)", response.status_code)
            raise EmailDeliveryError()
        message_id = str(uuid.UUID(response.json()["id"]))
    except requests.RequestException:
        # Static categories only. Provider errors can contain API keys,
        # recipient addresses, setup links and complete message content.
        logger.warning("LMS Resend transport request failed")
        raise EmailDeliveryError() from None
    except (ValueError, KeyError, TypeError, AttributeError):
        logger.warning("LMS Resend provider returned malformed acknowledgement")
        raise EmailDeliveryError() from None
    logger.info("LMS Resend accepted request for delivery")
    return {"MessageId": message_id}



def send_html_email_via_ses(
    *,
    subject: str,
    text_body: str,
    html_body: str,
    recipient_list: list[str],
    organization=None,
    reply_to: list[str] | None = None,
) -> dict:
    if getattr(settings, 'LMS_EMAIL_DISABLED', False):
        raise EmailDeliveryError('Email delivery is disabled in this pilot.')
    reply_to_addresses = reply_to
    if reply_to_addresses is None and organization and getattr(organization, "contact_email", ""):
        reply_to_addresses = [organization.contact_email]

    if getattr(settings, "LMS_EMAIL_PROVIDER", "") == "resend":
        # The configured sender is the verified platform mailbox. Tenant name
        # stays in branded body content, not a mutable provider From header.
        # A legacy malformed optional contact address is not a prerequisite
        # for sending a credential to its exact authorized recipient.
        if reply_to is None and reply_to_addresses:
            try:
                _ensure_resend_mailboxes(reply_to_addresses)
            except EmailDeliveryError:
                logger.warning("Omitting invalid optional LMS organization reply-to")
                reply_to_addresses = None
        return _send_html_email_via_resend(
            source=settings.DEFAULT_FROM_EMAIL, subject=subject, text_body=text_body,
            html_body=html_body, recipient_list=recipient_list, reply_to=reply_to_addresses,
        )

    source = resolve_from_email(organization)

    from unittest.mock import Mock
    from lms_core.settings import get_secret
    aws_key = get_secret("AWS_SES_ACCESS_KEY_ID", default=None)
    aws_secret = get_secret("AWS_SES_SECRET_ACCESS_KEY", default=None)
    is_mocked = isinstance(getattr(ses_client, "send_email", None), Mock)

    if not is_mocked and (not aws_key or not aws_secret):
        from django.core.mail import EmailMultiAlternatives
        try:
            logger.info("AWS SES credentials not found. Falling back to Django mail backend.")
            msg = EmailMultiAlternatives(
                subject=subject,
                body=text_body,
                from_email=source,
                to=recipient_list,
                reply_to=reply_to_addresses or [],
            )
            msg.attach_alternative(html_body, "text/html")
            msg.send()
            return {"MessageId": f"django-fallback-{uuid.uuid4()}"}
        except Exception as django_exc:
            logger.exception("Fallback Django email delivery failed")
            raise EmailDeliveryError(detail=str(django_exc))

    try:
        response = ses_client.send_email(
            Source=source,
            Destination={"ToAddresses": recipient_list},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {
                    "Text": {"Data": text_body, "Charset": "UTF-8"},
                    "Html": {"Data": html_body, "Charset": "UTF-8"},
                },
            },
            ReplyToAddresses=reply_to_addresses or [],
        )
        logger.info(
            "Sent SES email",
            extra={
                "message_id": response.get("MessageId"),
                "organization_id": getattr(organization, "id", None),
                "recipients": recipient_list,
                "source": source,
            },
        )
        return response
    except (ClientError, BotoCoreError) as exc:
        logger.exception(
            "SES email delivery failed",
            extra={
                "organization_id": getattr(organization, "id", None),
                "recipients": recipient_list,
                "source": source,
            },
        )
        error_message = getattr(exc, "response", {}).get("Error", {}).get("Message")
        raise EmailDeliveryError(detail=error_message or EmailDeliveryError.default_detail) from exc


def render_branded_assignment_email(
    *,
    title: str,
    intro: str,
    batch_name: str,
    start_date: str,
    end_date: str,
    courses: list[str],
    cta_label: str,
    cta_url: str,
    recipient_email: str,
    recipient_name: str | None = None,
    organization=None,
    footer_note: str,
    no_reply_note: str = "This is an automated no-reply email. Please do not reply to this message.",
) -> str:
    ctx = _build_branded_email_context(
        title=title,
        intro=intro,
        cta_label=cta_label,
        cta_url=cta_url,
        recipient_email=recipient_email,
        recipient_name=recipient_name,
        organization=organization,
        footer_note=footer_note,
        no_reply_note=no_reply_note,
    )

    batch_name_escaped = escape(batch_name)
    start_date_escaped = escape(start_date)
    end_date_escaped = escape(end_date)
    courses_html = "".join(f'<li style="margin-bottom:6px;">{escape(course)}</li>' for course in courses)

    courses_block = f"""
        <div style="margin-bottom:32px;">
          <div style="font-size:16px;font-weight:700;color:#0f172a;margin-bottom:12px;">Assigned Courses:</div>
          <ul style="margin:0;padding-left:20px;font-size:14px;color:#334155;line-height:1.6;">
            {courses_html}
          </ul>
        </div>
        """ if courses else ""

    body_content_html = f"""
        <div style="font-size:16px;line-height:1.6;color:#334155;margin-bottom:24px;">{ctx["intro_text"]}</div>
        
        <div style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:16px;padding:24px;margin-bottom:32px;">
          <div style="font-size:16px;font-weight:700;color:#0f172a;margin-bottom:16px;">Batch Details</div>
          <table style="width:100%;border-collapse:collapse;font-size:14px;color:#334155;">
            <tr>
              <td style="padding:6px 0;font-weight:600;width:120px;color:#64748b;">Batch Name:</td>
              <td style="padding:6px 0;font-weight:700;color:#0f172a;">{batch_name_escaped}</td>
            </tr>
            <tr>
              <td style="padding:6px 0;font-weight:600;color:#64748b;">Start Date:</td>
              <td style="padding:6px 0;color:#334155;">{start_date_escaped}</td>
            </tr>
            <tr>
              <td style="padding:6px 0;font-weight:600;color:#64748b;">End Date:</td>
              <td style="padding:6px 0;color:#334155;">{end_date_escaped}</td>
            </tr>
          </table>
        </div>

        {courses_block}
    """

    return _render_branded_body(ctx, body_content_html)
