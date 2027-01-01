# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Pure render regression: shared presentation, independently served brand asset."""
from hashlib import sha1
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from lms_core.email_utils import (
    render_branded_assignment_email,
    render_branded_email,
    render_resend_password_reset_email,
)

LOGO = "https://app.vsph.in/lms/branding/vsph-logo-email.png"
WEBSITE = "https://vsph.in/"


class EmailMarkup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.images = []
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "img":
            self.images.append(attributes)
        if tag == "a":
            self.links.append(attributes.get("href"))


def assert_shared_brand(html, expected_cta):
    parsed = EmailMarkup(html)
    assert len(parsed.images) == 1
    assert parsed.images[0]["src"] == LOGO
    assert parsed.images[0]["alt"] == "VSPH"
    assert parsed.images[0]["width"] == "200"
    assert parsed.links == [expected_cta, expected_cta, WEBSITE]
    assert html.count('bgcolor="#001B44"') == 2
    assert 'bgcolor="#00255A"' in html
    assert "Learning Management System" in html
    assert "Innovation. Technology. People." in html
    assert "https://app.vsph.in/vsph-logo-email.png" not in html


@pytest.mark.parametrize("title, cta", [
    ("Set up your LMS account", "https://app.vsph.in/lms/reset-password?token=fixture&attempt=2"),
    ("Password Reset Request", "https://app.vsph.in/lms/reset-password?token=fixture"),
    ("Batch Assignment Confirmation", "https://app.vsph.in/lms/"),
    ("Account Deactivated", "mailto:support@example.invalid"),
    ("Student Deactivated", "https://app.vsph.in/lms/"),
    ("Teacher Deactivated", "https://app.vsph.in/lms/"),
    ("Org Admin Deactivated", "https://app.vsph.in/lms/"),
])
def test_existing_generic_formats_use_lms_asset_and_preserve_destination(title, cta):
    html = render_branded_email(
        title=title, intro="A <script>fictional update</script>",
        cta_label="Open & review", cta_url=cta,
        recipient_email="user@example.invalid",
        recipient_name="Name <fixture>", organization=SimpleNamespace(name="Org & Co"),
        footer_note="A <notice>",
    )
    assert_shared_brand(html, cta)
    assert "&lt;script&gt;fictional update&lt;/script&gt;" in html
    assert "<script>" not in html
    assert "Name &lt;fixture&gt;" in html and "Org &amp; Co" in html
    assert "A &lt;notice&gt;" in html and "Open &amp; review" in html


def test_special_reset_renderer_retains_same_validated_credential_destination():
    link = "https://app.vsph.in/lms/reset-password?token=fixture&attempt=2"
    html = render_resend_password_reset_email(
        recipient_email="user@example.invalid", organization_name="Org & Co", reset_link=link,
    )
    assert_shared_brand(html, link)
    assert "Org &amp; Co" in html
    assert "If you did not request a password reset" in html


def test_inactive_detailed_assignment_renderer_inherits_brand_without_losing_details():
    link = "https://app.vsph.in/lms/"
    html = render_branded_assignment_email(
        title="Assignment", intro="Start learning", batch_name="Batch <One>",
        start_date="Jan 1", end_date="Jan 31", courses=["Course & one", "Course two"],
        cta_label="Open LMS", cta_url=link, recipient_email="user@example.invalid",
        footer_note="Contact your coordinator",
    )
    assert_shared_brand(html, link)
    assert "Batch &lt;One&gt;" in html
    assert "Course &amp; one" in html and "Course two" in html
    assert "Jan 1" in html and "Jan 31" in html


def test_logo_exact_approved_crm_blob():
    asset = Path(__file__).resolve().parents[2] / "frontend/public/branding/vsph-logo-email.png"
    data = asset.read_bytes()
    blob = b"blob " + str(len(data)).encode() + b"\0" + data
    assert sha1(blob, usedforsecurity=False).hexdigest() == "d88b008537117a2fa899f610a5ba37d1691abbb4"
