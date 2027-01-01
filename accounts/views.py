# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import logging
from collections.abc import Mapping
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import (
    extend_schema,
    OpenApiResponse,
    inline_serializer,
)
from rest_framework import serializers as drf_serializers
from rest_framework import viewsets, status, filters, mixins
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rbac.models import Role, UserRole
from rbac.permissions import IsSuperAdmin, IsSelf
from lms_core.email_utils import (
    EmailDeliveryError,
    ensure_email_recipients,
    build_frontend_url,
    render_branded_email,
    render_resend_password_reset_email,
    send_html_email_via_ses,
)
from accounts.authentication import PASSWORD_CHANGE_ONLY_CLAIM
from accounts.credential_links import (
    CredentialLinkError,
    INVITE_EXPIRY_SECONDS,
    MSG_ACCOUNT_INACTIVE,
    build_invite_token as _build_signed_token,
    build_password_reset_token,
    resolve_credential_link,
)
from .models import InviteToken
from accounts.onboarding import account_candidates, canonical_email, deliver_invitation_batch
from .serializers import (
    UserSerializer,
    UserUpdateSerializer,
    UserInviteSerializer,
    UserBulkUploadSerializer,
    LoginSerializer,
    AcceptInviteSerializer,
    ForgotPasswordSerializer,
    ResetPasswordSerializer,
    ChangePasswordSerializer,
)

User = get_user_model()
logger = logging.getLogger(__name__)

MSG_ACTIVATE_ACCOUNT = "Please accept your invitation to activate your account."
MSG_LOGIN_INVITE_EXPIRED = "Your invitation has expired. Please contact your administrator."
MSG_ORG_INACTIVE = "Your account is associated with an inactive organization. Please contact your administrator."


def check_user_active_and_invited_status(user):
    if user.status == User.STATUS_EXPIRED or user.effective_status == User.STATUS_EXPIRED:
        return Response(
            {"detail": MSG_LOGIN_INVITE_EXPIRED},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if user.effective_status in [User.STATUS_PENDING, User.STATUS_REINVITED]:
        return Response(
            {"detail": MSG_ACTIVATE_ACCOUNT},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not user.is_active:
        return Response(
            {"detail": MSG_ACCOUNT_INACTIVE},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return None


def _get_user_org_memberships(user):
    from organizations.models import OrganizationMember

    return OrganizationMember.objects.filter(user=user)


def _get_active_org_memberships(user):
    from organizations.models import OrganizationMember

    return OrganizationMember.objects.filter(
        user=user,
        is_active=True,
        organization__is_active=True,
        organization__is_deleted=False,
    ).select_related("organization", "role").prefetch_related("roles")


def _build_orgs_payload(memberships, include_name=False):
    orgs_data = []
    for membership in memberships:
        org_payload = {
            "org_id": membership.organization.id,
            "role": membership.role.name,
            "logo": membership.organization.logo.url if getattr(membership.organization, "logo", None) else None,
        }
        if include_name:
            org_payload["org_name"] = membership.organization.name
        orgs_data.append(org_payload)
    return orgs_data


# ── Password Authentication ──────────────────────────────────────────────────


@transaction.atomic
def _send_invite_link(user_email: str, organization=None, created_by=None, *, resend=False):
    """Issue one target-bound invitation; rejected delivery preserves old state."""
    if (getattr(settings, "LMS_EMAIL_DISABLED", False)
            or (getattr(settings, "LMS_EMAIL_PROVIDER", "") != "resend"
                and settings.EMAIL_BACKEND.endswith(("console.EmailBackend", "dummy.EmailBackend")))):
        raise EmailDeliveryError()
    matches = account_candidates(user_email, lock=True)
    if len(matches) != 1:
        raise EmailDeliveryError()
    user = matches[0]
    if resend and created_by:
        actor = User.objects.filter(pk=created_by.pk, is_active=True, must_change_password=False).first()
        if not actor:
            raise PermissionDenied()
        if not actor.is_superuser:
            from organizations.accounts import can_reinvite
            from organizations.models import OrganizationMember
            if not organization or not can_reinvite(user, organization) or not OrganizationMember.objects.filter(
                user=actor, organization=organization, role__name="org_admin", is_active=True,
                organization__is_active=True, organization__is_deleted=False,
            ).exists() or not OrganizationMember.objects.filter(
                user=user, organization=organization, is_active=True,
            ).exists():
                raise PermissionDenied()
    if user.is_active:
        return False
    if user.status not in (User.STATUS_PENDING, User.STATUS_REINVITED, User.STATUS_EXPIRED):
        raise drf_serializers.ValidationError({"detail": "Only pending, reinvited or expired accounts can receive an invitation."})
    ensure_email_recipients([user.email])

    # The same account row is locked for issuance and redemption. Keep token
    # revocation/counter updates in the delivery transaction, so a provider
    # failure does not strand the account or invalidate a still-valid old link.
    previous = InviteToken.objects.filter(user=user)
    is_resend = resend or previous.exists() or user.last_invited_at is not None
    count = user.reinvite_count + int(is_resend)
    now = timezone.now()
    previous.filter(is_revoked=False).update(is_revoked=True)
    signed_value = _build_signed_token(user.email)
    InviteToken.objects.create(
        user=user, token=signed_value, expires_at=now + timedelta(seconds=INVITE_EXPIRY_SECONDS),
        attempt_number=count + 1, created_by=created_by, organization=organization,
    )
    user.last_invited_at = now
    user.reinvite_count = count
    user.status = User.STATUS_REINVITED if is_resend else User.STATUS_PENDING
    user.save(update_fields=["last_invited_at", "status", "reinvite_count"])

    try:
        invite_link = f"{build_frontend_url('/lms/reset-password')}?{urlencode({'token': signed_value})}"
        organization_name = getattr(organization, "name", "") or "VSPH LMS"
        text_message = (
            f"You've been invited to join {organization_name}. "
            f"Accept your invitation and set your password here: {invite_link}\n"
            "This link will expire in 7 days and can be used once."
        )
        html_message = render_branded_email(
            title="Set up your LMS account",
            intro=(f"You have been invited to join {organization_name}. "
                   "Use the button below to choose your password and activate your account. "
                   "This invitation link will expire in 7 days and can be used once."),
            cta_label="Set password", cta_url=invite_link, recipient_email=user.email,
            organization=organization,
            footer_note="You can also copy and paste this secure invitation link into your browser.",
        )
        send_html_email_via_ses(
            subject="You have been invited to LMS", text_body=text_message,
            html_body=html_message, recipient_list=[user.email], organization=organization,
        )
    except Exception:
        logger.warning("LMS invitation delivery was not accepted")
        raise EmailDeliveryError() from None
    return True


class VerifyInviteTokenView(APIView):
    """
    GET /api/auth/verify-invite/?token=...
    Read-only verification of an invitation or password reset link.
    Returns the existing validation status and email for a usable link.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        try:
            link = resolve_credential_link(request.query_params.get("token"), allow_reset=True)
        except CredentialLinkError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "detail": "Token is valid.",
                "email": link.user.email,
                "is_valid": True
            },
            status=status.HTTP_200_OK
        )


def _send_password_reset_link(user_email: str, organization=None):
    matches = account_candidates(user_email)
    user = matches[0] if len(matches) == 1 else None
    if user is None or not user.is_active or user.effective_status != User.STATUS_ACTIVE:
        return
    token = build_password_reset_token(user)

    # Both credential link types use the shared password-setting screen.
    reset_link = f"{build_frontend_url('/lms/reset-password')}?{urlencode({'token': token})}"
    organization_name = getattr(organization, "name", "") or "LMS"

    text_message = (
        f"Reset your {organization_name} password using the link below: {reset_link}\n"
        "This link will expire in 7 days. Use the set-password page to complete it."
    )
    html_message = render_branded_email(
        title="Password Reset Request",
        intro=(
            f"We received a request to reset your {organization_name} password. "
            "Use the button below to choose a new password. "
            "This secure link will expire in 7 days."
        ),
        cta_label="Reset Password",
        cta_url=reset_link,
        recipient_email=user_email,
        organization=organization,
        footer_note="If you did not request a password reset, you can safely ignore this email.",
    )

    if getattr(settings, "LMS_EMAIL_PROVIDER", "") == "resend":
        text_message = (
            f"Reset your {organization_name} password using the link below: {reset_link}\n"
            "This link expires. If you did not request a reset, ignore this email."
        )
        html_message = render_resend_password_reset_email(
            recipient_email=user_email, organization_name=organization_name, reset_link=reset_link,
        )

    send_html_email_via_ses(
        subject="Reset your LMS password",
        text_body=text_message,
        html_body=html_message,
        recipient_list=[user_email],
        organization=organization,
    )


def _build_org_data(member):
    roles_list = [r.name for r in member.roles.all()]
    if not roles_list and member.role:
        roles_list = [member.role.name]
        
    primary_role = member.role.name if member.role else None
    if not primary_role and roles_list:
        primary_role = roles_list[0]
        
    logo_url = member.organization.logo.url if getattr(member.organization, "logo", None) else None
    
    return {
        "org_id": member.organization.id,
        "org_name": member.organization.name,
        "role": primary_role,
        "roles": roles_list,
        "logo": logo_url,
        "primary_color": member.organization.primary_color,
        "accent_color": member.organization.accent_color,
    }


class LoginView(APIView):
    """
    POST /api/auth/login/
    Expects email and password and returns JWT tokens.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_login"

    def _validate_credentials(self, email, password):
        matches = account_candidates(email)
        if len(matches) == 1 and matches[0].check_password(password):
            return matches[0]
        return None

    def _validate_user_status(self, user):
        return check_user_active_and_invited_status(user)

    @extend_schema(
        tags=["Authentication"],
        summary="Login",
        description="Authenticate with email and password to obtain access and refresh tokens.",
        request=LoginSerializer,
        responses={
            200: inline_serializer(
                name="LoginResponse",
                fields={
                    "access": drf_serializers.CharField(),
                    "refresh": drf_serializers.CharField(),
                    "user": UserSerializer(),
                },
            ),
            400: OpenApiResponse(description="Invalid credentials."),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = getattr(serializer, "validated_data", {})
        email = str(validated_data.get("email", ""))
        password = str(validated_data.get("password", ""))

        user = self._validate_credentials(email, password)
        if not user:
            return Response(
                {"detail": "Invalid credentials."}, status=status.HTTP_400_BAD_REQUEST
            )

        status_response = self._validate_user_status(user)
        if status_response:
            return status_response

        # ── Organization Data & Payload ──────────────────────────────────────────
        active_memberships = _get_active_org_memberships(user)

        if not user.is_superuser and not active_memberships.exists():
            return Response(
                {"detail": "Your account or organization is currently inactive. Please contact support."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        if user.must_change_password:
            refresh = RefreshToken.for_user(user)
            refresh[PASSWORD_CHANGE_ONLY_CLAIM] = True
            update_last_login(None, user)
            # No tenant data or roles are returned until the password changes.
            return Response({
                "refresh": str(refresh),
                "access": str(refresh.access_token),
                "user": {"id": str(user.pk), "email": user.email, "must_change_password": True},
                "organizations": [],
                "must_change_password": True,
            }, status=status.HTTP_200_OK)

        orgs_data = [_build_org_data(member) for member in active_memberships]

        refresh = RefreshToken.for_user(user)
        refresh["organizations"] = orgs_data

        # Update last login
        update_last_login(None, user)

        return Response(
            {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
                "user": UserSerializer(user, context={"request": request}).data,
                "organizations": orgs_data,
                "must_change_password": user.must_change_password,
            },
            status=status.HTTP_200_OK,
        )


class ForgotPasswordView(APIView):
    """
    POST /api/auth/forgot-password/
    Sends a password reset link to the provided email address.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_password_reset_email"

    @extend_schema(
        tags=["Authentication"],
        summary="Forgot password",
        description=(
            "Send a password reset link to the user's email address. "
            "The response does not reveal whether the email is registered."
        ),
        request=ForgotPasswordSerializer,
        responses={
            200: inline_serializer(
                name="ForgotPasswordResponse",
                fields={"detail": drf_serializers.CharField()},
            ),
        },
    )
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get("email", "")

        candidates = account_candidates(email)
        user = candidates[0] if len(candidates) == 1 else None
        if user and user.is_active and user.effective_status == User.STATUS_ACTIVE:
            membership = _get_active_org_memberships(user).first()
            try:
                _send_password_reset_link(
                    user.email,
                    organization=getattr(membership, "organization", None),
                )
            except EmailDeliveryError:
                if getattr(settings, "LMS_EMAIL_PROVIDER", "") != "resend":
                    raise
                # Match the nonexistent-account response; no provider message
                # or recipient identifying information escapes.
                logger.warning("LMS password reset delivery was not accepted")

        return Response(
            {
                "detail": (
                    "If the address is eligible, check your inbox for a password reset link."
                    if getattr(settings, "LMS_EMAIL_PROVIDER", "") == "resend" else
                    "If an account with that email exists, a password reset link has been sent."
                )
            },
            status=status.HTTP_200_OK,
        )


def _complete_credential_link(request, token: str, password: str, *, reset_endpoint: bool) -> Response:
    """Validate and consume a credential link as one account transaction."""

    try:
        with transaction.atomic():
            link = resolve_credential_link(token, allow_reset=reset_endpoint, for_update=True)
            user = link.user
            active_memberships = list(_get_active_org_memberships(user))
            # Keep the existing no-membership legacy allowance, but deny users
            # whose existing memberships are all inactive before any write.
            if (
                not user.is_superuser
                and not active_memberships
                and _get_user_org_memberships(user).exists()
            ):
                return Response(
                    {"detail": MSG_ORG_INACTIVE},
                    status=status.HTTP_403_FORBIDDEN,
                )

            try:
                validate_password(password, user)
            except DjangoValidationError as exc:
                raise drf_serializers.ValidationError({"password": exc.messages}) from None
            user.set_password(password)
            user.must_change_password = False
            update_fields = ["password", "must_change_password"]
            if link.invite is not None:
                user.is_active = True
                user.status = User.STATUS_ACTIVE
                update_fields.extend(["is_active", "status"])
            user.save(update_fields=update_fields)

            if link.invite is not None:
                link.invite.is_used = True
                link.invite.is_revoked = True
                link.invite.save(update_fields=["is_used", "is_revoked"])

            refresh = RefreshToken.for_user(user)
            if reset_endpoint:
                # Preserve the reset endpoint's existing scalar organization
                # claims and top-level organizations response.
                org_data = _build_orgs_payload(active_memberships, include_name=True)
                for claim in ("org_id", "org_name", "role", "logo"):
                    refresh[claim] = org_data[0][claim] if org_data else None
                payload = {
                    "access": str(refresh.access_token),
                    "refresh": str(refresh),
                    "user": UserSerializer(user).data,
                    "organizations": org_data,
                }
            else:
                # Preserve the accept-invite endpoint's organization-list
                # claim, request-aware user serializer and last-login behavior.
                refresh["organizations"] = [_build_org_data(member) for member in active_memberships]
                update_last_login(None, user)
                payload = {
                    "refresh": str(refresh),
                    "access": str(refresh.access_token),
                    "user": UserSerializer(user, context={"request": request}).data,
                }
            return Response(payload, status=status.HTTP_200_OK)
    except CredentialLinkError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)


class ResetPasswordView(APIView):
    """
    POST /api/auth/reset-password/
    Sets a new password after verifying a password reset link or persisted invitation.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_token"

    @extend_schema(
        tags=["Authentication"],
        summary="Reset password",
        description=(
            "Verify a password reset link token, set a new password, and obtain access and refresh tokens."
        ),
        request=inline_serializer(
            name="ResetPasswordRequest",
            fields={
                "token": drf_serializers.CharField(help_text="Signed token from password reset email"),
                "password": drf_serializers.CharField(write_only=True, help_text="New password"),
            },
        ),
        responses={
            200: inline_serializer(
                name="ResetPasswordResponse",
                fields={
                    "access": drf_serializers.CharField(),
                    "refresh": drf_serializers.CharField(),
                    "user": UserSerializer(),
                },
            ),
            400: OpenApiResponse(description="Invalid or expired token."),
        },
    )
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return _complete_credential_link(
            request,
            serializer.validated_data["token"],
            serializer.validated_data["password"],
            reset_endpoint=True,
        )


class ChangePasswordView(APIView):
    """
    POST /api/auth/change-password/
    Allows an authenticated user to change their password by providing current_password, new_password, and confirm_password.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Authentication"],
        summary="Change password",
        description="Change password for the currently authenticated user.",
        request=ChangePasswordSerializer,
        responses={
            200: inline_serializer(
                name="ChangePasswordResponse",
                fields={
                    "detail": drf_serializers.CharField(),
                },
            ),
            400: OpenApiResponse(description="Validation error (e.g. incorrect current password, passwords do not match)."),
            401: OpenApiResponse(description="Unauthorized."),
        },
    )
    def post(self, request):
        with transaction.atomic():
            # Validate against the current password under a row lock, not a
            # stale request user from a concurrent password change.
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if not user.is_active:
                return Response({"detail": MSG_ACCOUNT_INACTIVE}, status=status.HTTP_403_FORBIDDEN)
            request.user = user
            serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
            serializer.is_valid(raise_exception=True)
            new_password = serializer.validated_data["new_password"]
            if user.must_change_password:
                try:
                    validate_password(new_password, user)
                except DjangoValidationError as exc:
                    raise drf_serializers.ValidationError({"new_password": exc.messages}) from None
            user.set_password(new_password)
            user.must_change_password = False
            user.save(update_fields=["password", "must_change_password"])

        return Response(
            {"detail": "Password changed successfully."},
            status=status.HTTP_200_OK,
        )


# ── Logout view — blacklists the refresh token ────────────────────────────────


class LogoutView(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Authentication"],
        summary="Logout",
        description=(
            "Blacklists the provided **refresh** token, effectively logging the user out. "
            "The access token will still be valid until it expires (60 min), so clients "
            "should discard it locally."
        ),
        request=inline_serializer(
            name="LogoutRequest",
            fields={"refresh": drf_serializers.CharField()},
        ),
        responses={
            205: inline_serializer(
                name="LogoutResponse",
                fields={"detail": drf_serializers.CharField()},
            ),
            400: OpenApiResponse(description="Missing or invalid refresh token."),
        },
    )
    @action(detail=False, methods=["post"])
    def logout(self, request):
        refresh_token = request.data.get("refresh") if isinstance(request.data, Mapping) else None
        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invalid_response = Response(
            {"detail": "Invalid or expired token."},
            status=status.HTTP_400_BAD_REQUEST,
        )
        if not isinstance(refresh_token, str):
            return invalid_response

        try:
            token = RefreshToken(refresh_token)
            requester_id = getattr(request.user, api_settings.USER_ID_FIELD)
            if str(token.get(api_settings.USER_ID_CLAIM)) != str(requester_id):
                return invalid_response
            from accounts.portal_sso import SESSION_CLAIM
            portal_session_id = request.auth.get(SESSION_CLAIM) if request.auth is not None else None
            if token.get(SESSION_CLAIM) != portal_session_id:
                return invalid_response
            if portal_session_id:
                from accounts.models import PortalSSOSession
                PortalSSOSession.objects.filter(pk=portal_session_id, user_id=requester_id).update(revoked=True, entitlement_ciphertext="")
            token.blacklist()
        except TokenError:
            return invalid_response

        return Response(
            {"detail": "Successfully logged out."},
            status=status.HTTP_205_RESET_CONTENT,
        )


# ── User ViewSet ──────────────────────────────────────────────────────────────


class UserViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Platform user management for superadmins plus /users/me/ for every signed-in user.
    """
    queryset = User.objects.filter(is_deleted=False)
    serializer_class = UserSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["email", "first_name", "last_name"]
    ordering_fields = ["email", "first_name", "last_name", "date_joined"]
    ordering = ["-date_joined"]

    def get_permissions(self):
        # IsSelf has no has_permission, so list/create/destroy stay superadmin-only.
        if self.action == "me":
            return [IsAuthenticated()]
        if self.action == "list":
            return [IsSuperAdmin()]
        if self.action in ["retrieve", "update", "partial_update"]:
            return [(IsSuperAdmin | IsSelf)()]
        if self.action in ["create", "destroy", "bulk_upload"]:
            return [IsSuperAdmin()]
        return super().get_permissions()

    def get_queryset(self):
        from organizations.models import OrganizationMember

        qs = User.objects.prefetch_related(
            "roles__role",
            "organization_memberships__organization",
            "organization_memberships__role",
            "organization_memberships__roles",
        )
        if self.action != "list":
            return qs

        role = (self.request.query_params.get("role") or "").strip()
        if role:
            role_ids = UserRole.objects.filter(
                role__name=role, is_deleted=False
            ).values("user_id")
            member_ids = OrganizationMember.objects.filter(
                is_deleted=False, is_active=True
            ).filter(
                Q(role__name=role) | Q(roles__name=role)
            ).values("user_id")
            if role == "superadmin":
                qs = qs.filter(is_superuser=True)
            else:
                qs = qs.filter(Q(id__in=role_ids) | Q(id__in=member_ids))

        org_id = (self.request.query_params.get("organization") or "").strip()
        if org_id:
            if not org_id.isdigit():
                return qs.none()
            member_ids = OrganizationMember.objects.filter(
                organization_id=int(org_id), is_deleted=False
            ).values("user_id")
            qs = qs.filter(id__in=member_ids)
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return UserInviteSerializer
        if self.action in ["update", "partial_update"]:
            return UserUpdateSerializer
        return UserSerializer

    def create(self, request, *args, **kwargs):
        from organizations.models import Organization, OrganizationMember

        serializer = UserInviteSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data.get("_resolved_role")
        org_id = serializer.validated_data.get("organization_id")
        if role is None or role.name not in ("superadmin", "org_admin", "teacher", "student"):
            return Response({"role_id": ["Invalid account role."]}, status=status.HTTP_400_BAD_REQUEST)
        organization = None
        if role.name != "superadmin":
            if not org_id:
                return Response({"organization_id": ["Organization is required."]}, status=status.HTTP_400_BAD_REQUEST)
            organization = Organization.objects.filter(id=org_id, is_active=True).first()
            if not organization:
                return Response({"organization_id": ["Organization not found or inactive."]}, status=status.HTTP_400_BAD_REQUEST)

        # A setup link is a bearer credential. Preserve the old single-account
        # creation rule that disallows console/dummy credential delivery.
        if (getattr(settings, "LMS_EMAIL_DISABLED", False)
                or (getattr(settings, "LMS_EMAIL_PROVIDER", "") != "resend"
                    and settings.EMAIL_BACKEND.endswith(("console.EmailBackend", "dummy.EmailBackend")))):
            raise EmailDeliveryError()
        ensure_email_recipients([serializer.validated_data["email"]])
        with transaction.atomic():
            # The invite serializer already creates a pending, inactive account
            # with an unusable password. Do not generate or email a password.
            user = serializer.save()
            if role.name == "superadmin":
                UserRole.objects.get_or_create(user=user, role=role)
            else:
                OrganizationMember.objects.create(organization=organization, user=user, role=role)
            try:
                _send_invite_link(
                    user.email, organization=organization, created_by=request.user
                )
            except Exception:
                logger.warning("LMS account setup email delivery was not accepted")
                raise EmailDeliveryError() from None
        user.refresh_from_db()
        return Response(
            UserSerializer(user, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=["Users"],
        summary="Bulk upload users (CSV/XLSX)",
        request=UserBulkUploadSerializer,
    )
    @action(
        detail=False,
        methods=["post"],
        url_path="bulk-upload",
        parser_classes=[MultiPartParser, FormParser],
    )
    def bulk_upload(self, request):
        import pandas as pd
        from organizations.models import Organization, OrganizationMember
        from organizations.views import _parse_file_to_df

        upload = UserBulkUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)

        role = Role.objects.filter(id=upload.validated_data["role_id"]).first()
        if role is None or role.name not in ("org_admin", "teacher", "student"):
            return Response(
                {"role_id": ["Only org_admin, teacher or student roles can be assigned."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        organization = Organization.objects.filter(
            id=upload.validated_data["organization_id"], is_active=True
        ).first()
        if not organization:
            return Response(
                {"organization_id": ["Organization not found or inactive."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        df, error_response = _parse_file_to_df(upload.validated_data["file"])
        if error_response:
            return error_response
        if df.empty:
            return Response(
                {"detail": "No user rows found in the file."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        def cell(value):
            if pd.isna(value):
                return ""
            if isinstance(value, float) and value.is_integer():
                return str(int(value))
            return str(value).strip()

        pending = []
        row_errors = []
        seen_emails = set()
        for row_number, (_, row) in enumerate(df.iterrows(), start=2):
            raw = row.to_dict()
            email = cell(raw.get("email"))
            serializer = UserInviteSerializer(
                data={
                    "email": email,
                    "first_name": cell(raw.get("first_name")),
                    "last_name": cell(raw.get("last_name")),
                    "phone_number": cell(raw.get("phone_number")),
                    "role_id": role.id,
                    "organization_id": organization.id,
                },
                context={"request": request},
            )
            valid = serializer.is_valid()
            errors = {key: [str(msg) for msg in msgs] for key, msgs in serializer.errors.items()}
            if email and canonical_email(email) in seen_emails:
                errors["email"] = ["Duplicate email in file."]
            if email:
                seen_emails.add(canonical_email(email))
            if errors:
                row_errors.append({"row": row_number, "email": email, "errors": errors})
            elif valid:
                pending.append(serializer)

        if row_errors:
            return Response(
                {
                    "message": "File has validation errors. No changes were applied.",
                    "row_errors": row_errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            users = []
            for serializer in pending:
                user = serializer.save()
                OrganizationMember.objects.create(
                    organization=organization, user=user, role=role
                )
                users.append(user)

        invitation_delivery = deliver_invitation_batch(
            [(user, organization, request.user) for user in users], sender=_send_invite_link,
        )
        return Response(
            {
                "created_count": len(users),
                "invitation_delivery": invitation_delivery,
                "users": UserSerializer(
                    users, many=True, context={"request": request}
                ).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.pk == request.user.pk:
            return Response(
                {"detail": "You cannot delete your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.is_superuser and not User.objects.filter(
            is_superuser=True, is_active=True
        ).exclude(pk=instance.pk).exists():
            return Response(
                {"detail": "Cannot delete the last active Super Admin."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            # Keep the same user → invitation lock order as issuance and acceptance.
            instance = get_object_or_404(User.objects.select_for_update(), pk=instance.pk)
            instance.organization_memberships.update(
                is_active=False, is_deleted=True, deleted_at=timezone.now()
            )
            InviteToken.objects.filter(user=instance, is_revoked=False).update(
                is_revoked=True
            )
            instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = UserUpdateSerializer(
            instance, data=request.data, partial=partial, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(instance, context={"request": request}).data)

    @extend_schema(
        tags=["Users"],
        summary="My profile (GET) / Update my profile (PATCH)",
        description=(
            "**GET** — Returns the profile of the currently authenticated user.\n\n"
            "**PATCH** — Partially updates the profile of the currently authenticated user."
        ),
        responses={200: UserSerializer},
    )
    @action(
        detail=False, methods=["get", "patch"], permission_classes=[IsAuthenticated]
    )
    def me(self, request):
        """Retrieve or update the currently authenticated user's own profile."""
        if request.method == "GET":
            serializer = UserSerializer(request.user, context={"request": request})
            return Response(serializer.data)

        serializer = UserUpdateSerializer(
            request.user, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user, context={"request": request}).data)


class AcceptInviteView(APIView):
    """
    POST /api/auth/accept-invite/
    Consumes a persisted invitation, activates the pending account and returns JWT tokens.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_token"

    @extend_schema(
        tags=["Authentication"],
        summary="Accept Invite",
        description="Verify an invite link token, set the user's password, and obtain access and refresh tokens.",
        request=AcceptInviteSerializer,
        responses={
            200: inline_serializer(
                name="AcceptInviteResponse",
                fields={
                    "access": drf_serializers.CharField(),
                    "refresh": drf_serializers.CharField(),
                    "user": UserSerializer(),
                },
            ),
            400: OpenApiResponse(
                description="Invalid or expired token, or invalid password."
            ),
        },
    )
    def post(self, request):
        serializer = AcceptInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return _complete_credential_link(
            request,
            serializer.validated_data["token"],
            serializer.validated_data["password"],
            reset_endpoint=False,
        )


# ── Reinvite ──────────────────────────────────────────────────────────────────


class ReinviteView(APIView):
    """
    POST /api/users/{identifier}/reinvite/
    Resend the invitation email to a user who has not yet accepted their invite.
    'identifier' can be a User UUID or Email.
    - Invalidates any previous active invite tokens.
    - Generates a fresh token with a new 7-day expiry.
    - Updates reinvite_count and last_invited_at on the user.
    - Accessible by SuperAdmin and OrgAdmin.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Users"],
        summary="Reinvite user",
        description=(
            "Resend an invitation email to a user who hasn't accepted yet. "
            "The {identifier} can be a User UUID or Email address. "
            "Invalidates any previous invite link and generates a fresh one. "
            "Only a pending account can receive a new link."
        ),
        responses={
            200: inline_serializer(
                name="ReinviteResponse",
                fields={
                    "detail": drf_serializers.CharField(),
                    "reinvite_count": drf_serializers.IntegerField(),
                    "last_invited_at": drf_serializers.DateTimeField(),
                },
            ),
            400: OpenApiResponse(description="User has already accepted their invite or cannot be reinvited."),
            403: OpenApiResponse(description="You do not have permission to reinvite this user."),
            404: OpenApiResponse(description="User not found."),
        },
    )
    def post(self, request, identifier):
        from organizations.models import Organization, OrganizationMember
        from organizations.accounts import can_reinvite
        import uuid
        import logging

        logger = logging.getLogger(__name__)

        # 1. Fetch the target user (by UUID or Email)
        target_user = None
        
        # Try UUID lookup
        try:
            val = uuid.UUID(identifier)
            target_user = User.objects.filter(id=val).first()
        except ValueError:
            # Not a UUID, try email lookup
            matches = account_candidates(identifier)
            target_user = matches[0] if len(matches) == 1 else None

        if not target_user:
            return Response(
                {"detail": "User not found with the provided identifier (UUID or Email)."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if target_user.is_deleted:
            return Response(
                {"detail": "Cannot reinvite a deleted user."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Permission check: Requester must be superuser or org_admin of an org where target is a pending member
        target_memberships = OrganizationMember.objects.filter(
            user=target_user, is_active=True, organization__is_active=True, organization__is_deleted=False
        ).values_list('organization_id', flat=True)

        if request.user.is_superuser:
            if target_user.is_active or target_user.status not in (
                User.STATUS_PENDING, User.STATUS_REINVITED, User.STATUS_EXPIRED
            ):
                return Response(
                    {"detail": "Only pending, reinvited or expired users can be reinvited."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            target_mem = OrganizationMember.objects.filter(
                user=target_user, is_active=True, organization__is_active=True, organization__is_deleted=False
            ).select_related('organization').first()
            org = None if target_user.is_superuser else (target_mem.organization if target_mem else None)
            if not target_user.is_superuser and org is None:
                return Response({"detail": "Assign this account to an active organization before resending its invitation."},
                                status=status.HTTP_400_BAD_REQUEST)
        else:
            admin_membership = OrganizationMember.objects.filter(
                user=request.user,
                organization_id__in=target_memberships,
                role__name='org_admin',
                is_active=True, organization__is_active=True, organization__is_deleted=False,
            ).select_related('organization').first()

            # Only a superuser may reinvite an active or shared account
            if not admin_membership or not can_reinvite(target_user, admin_membership.organization):
                return Response(
                    {"detail": "You do not have permission to reinvite this user."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            org = admin_membership.organization

        # Keep the previous invitation intact if the provider rejects the resend.
        try:
            accepted = _send_invite_link(
                target_user.email, organization=org, created_by=request.user, resend=True,
            )
        except (EmailDeliveryError, PermissionDenied, drf_serializers.ValidationError):
            raise
        except Exception:
            logger.warning("LMS reinvitation delivery was not accepted")
            raise EmailDeliveryError() from None
        if accepted is False:
            return Response({"detail": "The account is already active."}, status=status.HTTP_400_BAD_REQUEST)
        target_user.refresh_from_db()
        return Response(
            {
                "detail": "Invitation email accepted for delivery.",
                "reinvite_count": target_user.reinvite_count,
                "last_invited_at": target_user.last_invited_at,
            },
            status=status.HTTP_200_OK,
        )



