# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import re

from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import AuditLog, Organization

ORG_PATH_RE = re.compile(r"^/lms/api/organizations/(\d+)/")
NODE_PATH_RE = re.compile(r"^/lms/api/nodes/(\d+)/")
QUIZ_PATH_RE = re.compile(r"^/lms/api/quizzes/(\d+)/")
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SKIP_PREFIXES = ("/lms/api/schema", "/lms/api/docs", "/lms/api/redoc")
ACTION_BY_METHOD = {"POST": "Created", "PUT": "Updated", "PATCH": "Updated", "DELETE": "Deleted"}


class AuditLogMiddleware:
    """Records authenticated mutating API requests for the org audit trail."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            self._record(request, response)
        except Exception:
            # Audit logging must never break the request it is observing.
            pass
        return response

    def _record(self, request, response):
        if request.method not in MUTATING_METHODS or not request.path.startswith("/lms/api/"):
            return
        if request.path.startswith(SKIP_PREFIXES):
            return

        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            try:
                auth = JWTAuthentication().authenticate(request)
                user = auth[0] if auth else None
            except Exception:
                user = None
        if not (user and user.is_authenticated):
            return

        org_id = self._organization_id(request.path)

        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        ip_address = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")

        AuditLog.objects.create(
            organization_id=org_id,
            user=user,
            user_email=user.email,
            action=ACTION_BY_METHOD.get(request.method, request.method),
            method=request.method,
            path=request.path[:500],
            status_code=getattr(response, "status_code", 0) or 0,
            ip_address=(ip_address or "")[:64],
        )

    @staticmethod
    def _organization_id(path):
        """Resolve the affected tenant, never an arbitrary actor membership."""
        from curriculum.models import Node, Quiz

        match = ORG_PATH_RE.match(path)
        if match:
            org_id = int(match.group(1))
            return org_id if Organization.objects.filter(id=org_id).exists() else None
        match = NODE_PATH_RE.match(path)
        if match:
            return Node.objects.filter(pk=int(match.group(1))).values_list(
                "module__course__organization_id", flat=True
            ).first()
        match = QUIZ_PATH_RE.match(path)
        if match:
            return Quiz.objects.filter(pk=int(match.group(1))).values_list(
                "node__module__course__organization_id", flat=True
            ).first()
        # Login, profile changes, refresh/logout and other global operations
        # have no resource tenant. Keep them in the platform audit trail only.
        return None
