# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Purpose-bound credential links with database-backed invitation ownership."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from accounts.models import InviteToken, User

INVITE_EXPIRY_SECONDS = 7 * 24 * 60 * 60
RESET_PREFIX = "reset-v1"

MSG_INVALID_INVITE = "Invalid invite link."
MSG_INVITE_EXPIRED = "Your invitation has expired."
MSG_DELETED_ACCOUNT = "This invitation is no longer valid because the account was deleted."
MSG_INVITE_USED = "This invite link has already been used."
MSG_INVITE_REVOKED = "This invite link has been revoked. Please use the latest invite link."
MSG_ACCOUNT_INACTIVE = "Account is inactive. Please contact support."
MSG_FRESH_LINK = "This link is no longer valid. Please request a fresh link."
MSG_INVALID_RESET = "Invalid or expired password reset link. Please request a fresh link."


class CredentialLinkError(Exception):
    """A credential link cannot be verified or used."""


class PasswordResetLinkGenerator(PasswordResetTokenGenerator):
    """Separate reset-link purpose from invitation and other Django token uses."""

    key_salt = "accounts.credential_links.PasswordResetLinkGenerator"


_reset_generator = PasswordResetLinkGenerator()


@dataclass(frozen=True)
class CredentialLink:
    """The current user and optional persisted invitation to be consumed."""

    user: User
    invite: InviteToken | None = None


def build_invite_token(user_email: str) -> str:
    """Keep the existing signed bearer format for database-backed invitations."""

    return TimestampSigner().sign(f"{user_email}:{uuid4().hex}")


def build_password_reset_token(user: User) -> str:
    """Use Django's password-state-bound reset token and an opaque user identifier."""

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return f"{RESET_PREFIX}.{uid}.{_reset_generator.make_token(user)}"


def _get_user(user_id: UUID, *, for_update: bool) -> User | None:
    users = User.all_objects.all()
    if for_update:
        users = users.select_for_update()
    return users.filter(pk=user_id).first()


def _resolve_reset_link(token: str, *, for_update: bool) -> CredentialLink:
    try:
        _, uid, digest = token.split(".", 2)
        user_id = UUID(force_str(urlsafe_base64_decode(uid)))
    except (ValueError, UnicodeError) as error:
        raise CredentialLinkError(MSG_INVALID_RESET) from error

    user = _get_user(user_id, for_update=for_update)
    if (
        user is None
        or user.is_deleted
        or not _reset_generator.check_token(user, digest)
    ):
        raise CredentialLinkError(MSG_INVALID_RESET)

    if not user.is_active or user.effective_status != User.STATUS_ACTIVE:
        raise CredentialLinkError(MSG_ACCOUNT_INACTIVE)

    return CredentialLink(user=user)


def _resolve_invite_link(token: str, *, for_update: bool) -> CredentialLink:
    signer = TimestampSigner()
    try:
        # Check authenticity before looking up the bearer token. Check age
        # after acquiring locks so an invitation cannot expire while waiting.
        payload = signer.unsign(token)
    except BadSignature as error:
        raise CredentialLinkError(MSG_INVALID_INVITE) from error

    identity = (
        InviteToken.objects.filter(token=token)
        .values_list("pk", "user_id")
        .first()
    )
    if identity is None:
        # Older stateless invite and password-reset strings share a signer and
        # cannot be safely distinguished, revoked or consumed exactly once.
        raise CredentialLinkError(MSG_FRESH_LINK)

    invite_id, user_id = identity
    # Acquire user first, then invitation; the issuer uses the same order.
    user = _get_user(user_id, for_update=for_update)
    invites = InviteToken.objects.all()
    if for_update:
        invites = invites.select_for_update()
    invite = invites.filter(pk=invite_id, user_id=user_id, token=token).first()

    if user is None or invite is None:
        raise CredentialLinkError(MSG_FRESH_LINK)

    if user.is_deleted or user.status == User.STATUS_DELETED:
        raise CredentialLinkError(MSG_DELETED_ACCOUNT)

    email = user.email.casefold()
    signed = payload.casefold()
    if signed != email and not signed.startswith(f"{email}:"):
        raise CredentialLinkError(MSG_INVALID_INVITE)

    if invite.is_used:
        raise CredentialLinkError(MSG_INVITE_USED)
    if invite.is_revoked:
        raise CredentialLinkError(MSG_INVITE_REVOKED)

    try:
        signer.unsign(token, max_age=INVITE_EXPIRY_SECONDS)
    except SignatureExpired as error:
        raise CredentialLinkError(MSG_INVITE_EXPIRED) from error
    except BadSignature as error:
        raise CredentialLinkError(MSG_INVALID_INVITE) from error

    if invite.expires_at <= timezone.now():
        raise CredentialLinkError(MSG_INVITE_EXPIRED)

    # An invitation activates a pending account; it must never double as a
    # password reset for an account that has already been activated.
    if user.is_active:
        raise CredentialLinkError(MSG_FRESH_LINK)
    if user.effective_status not in {User.STATUS_PENDING, User.STATUS_REINVITED}:
        raise CredentialLinkError(MSG_ACCOUNT_INACTIVE)

    return CredentialLink(user=user, invite=invite)


def resolve_credential_link(
    token: str | None, *, allow_reset: bool, for_update: bool = False
) -> CredentialLink:
    """Verify a credential link, optionally locking it for atomic consumption.

    This operation does not change lifecycle or token state. Call with
    for_update=True inside a transaction that also changes the credential
    and consumes the invitation.
    """

    if not token:
        raise CredentialLinkError("Token is required.")
    if not isinstance(token, str):
        raise CredentialLinkError(MSG_INVALID_INVITE)

    # Legacy TimestampSigner values always contain its colon separator,
    # even if an invited email begins with the reset prefix.
    if token.startswith(f"{RESET_PREFIX}.") and ":" not in token:
        if not allow_reset:
            raise CredentialLinkError(MSG_INVALID_INVITE)
        return _resolve_reset_link(token, for_update=for_update)

    return _resolve_invite_link(token, for_update=for_update)
