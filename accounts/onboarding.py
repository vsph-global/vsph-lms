# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Shared account identity and invitation delivery bookkeeping."""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from accounts.models import User

logger = logging.getLogger(__name__)


def canonical_email(email):
    return email.strip().casefold()


def account_candidates(email, *, lock=False):
    queryset = User.objects.filter(email__iexact=canonical_email(email))
    if lock:
        queryset = queryset.select_for_update()
    return list(queryset[:2])


@transaction.atomic
def get_or_create_pending_account(email, defaults=None):
    """One canonical new identity; never change existing shared credentials."""
    email = canonical_email(email)
    try:
        validate_email(email)
    except DjangoValidationError:
        raise ValidationError({"email": "Enter a valid email address."}) from None
    matches = account_candidates(email, lock=True)
    if len(matches) > 1:
        raise ValidationError({"email": "Multiple accounts match this address. Contact a platform administrator."})
    if matches:
        return matches[0], False
    fields = {**(defaults or {}), "is_active": False, "status": User.STATUS_PENDING}
    try:
        with transaction.atomic():
            return User.objects.create_user(email=email, password=None, **fields), True
    except IntegrityError:
        # A concurrent canonical creation may have won the unique-email race.
        matches = account_candidates(email, lock=True)
        if len(matches) != 1:
            raise ValidationError({"email": "An account with this email could not be created."}) from None
        return matches[0], False


def deliver_invitation_batch(items, *, sender):
    """Send after the batch's database writes; report every rejected recipient.

    Each item is a (User, organization, actor) tuple. The caller has performed
    authorization and resolved recipients, so the response can identify only
    its own failed rows. No raw provider response or token is returned.
    """
    accepted = skipped = 0
    failed = []
    seen = set()
    for user, organization, actor in items:
        if user.pk in seen:
            continue
        seen.add(user.pk)
        try:
            outcome = sender(user.email, organization=organization, created_by=actor)
            if outcome is False:
                skipped += 1
            else:
                accepted += 1
        except Exception:
            logger.warning("LMS batch invitation delivery was not accepted")
            failed.append({"id": str(user.pk), "email": user.email})
        user.refresh_from_db()
    return {"accepted_count": accepted, "failed_count": len(failed),
            "skipped_count": skipped, "failed_users": failed}


def invitation_headers(response, delivery):
    """Keep existing array-shaped organization bulk responses compatible."""
    for outcome in ("accepted", "failed", "skipped"):
        response[f"X-LMS-Invite-{outcome.title()}"] = str(delivery[f"{outcome}_count"])
    return response
