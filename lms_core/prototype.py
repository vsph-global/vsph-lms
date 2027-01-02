# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Enforce the synthetic pilot boundary before Django trusts proxy headers."""
from ipaddress import ip_address

from django.conf import settings
from django.core.files.storage import Storage
from django.core.files.uploadhandler import FileUploadHandler
from django.http import HttpResponse, JsonResponse
from django.utils.crypto import constant_time_compare
from rest_framework.exceptions import APIException


class PilotMediaUnavailable(APIException):
    status_code = 503
    default_detail = "File uploads and media are not available in this pilot."


class NoUploadHandler(FileUploadHandler):
    # Fileless multipart forms (course edits, etc.) continue to work.
    def new_file(self, *args, **kwargs):
        raise PilotMediaUnavailable()


class NoMediaStorage(Storage):
    def unavailable(self, *args, **kwargs):
        raise PilotMediaUnavailable()

    _open = _save = exists = delete = url = unavailable


class PilotBoundary:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        def finish(response):
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response

        if request.path_info == "/lms/healthz" and request.method in ("GET", "HEAD"):
            return finish(HttpResponse(status=204))
        # Render terminates TLS for its hostname. No proxy headers from direct
        # callers can influence Django's canonical host, scheme or throttle IP.
        supplied = request.META.pop("HTTP_X_LMS_EDGE_TOKEN", "")
        if not constant_time_compare(supplied, settings.LMS_EDGE_TOKEN):
            return finish(HttpResponse(status=404))
        if not request.path_info.startswith("/lms/api/"):
            return finish(HttpResponse(status=404))
        raw_ip = request.META.pop("HTTP_X_LMS_CLIENT_IP", "")
        try:
            if "%" in raw_ip:
                raise ValueError
            ip = str(ip_address(raw_ip))
        except ValueError:
            return finish(HttpResponse(status=400))
        for name in ("HTTP_FORWARDED", "HTTP_X_FORWARDED_HOST", "HTTP_X_REAL_IP"):
            request.META.pop(name, None)
        request.META.update(HTTP_HOST="app.vsph.in", HTTP_X_FORWARDED_PROTO="https",
                            HTTP_X_FORWARDED_FOR=ip, REMOTE_ADDR=ip)
        origin = request.META.get("HTTP_ORIGIN")
        if origin and origin != settings.PUBLIC_ORIGIN:
            return finish(HttpResponse(status=403))
        length = request.META.get("CONTENT_LENGTH")
        if length:
            try:
                if not 0 <= int(length) <= settings.PILOT_MAX_REQUEST_BYTES:
                    return finish(HttpResponse(status=413))
            except ValueError:
                return finish(HttpResponse(status=400))
        # Refuse these before account/token changes (forgot-password normally
        # returns an enumeration-resistant success even on mail failure).
        if request.method == "POST" and request.path_info.endswith(
            ("/bulk-upload/", "/bulk_upload/", "/bulk-upload-file/")
        ):
            return finish(JsonResponse({"detail": "File uploads are unavailable in this pilot."}, status=503))
        if settings.LMS_EMAIL_DISABLED and (request.path_info in ("/lms/api/auth/forgot-password/", "/lms/api/auth/reset-password/",
                                 "/lms/api/auth/verify-invite/", "/lms/api/auth/accept-invite/") or (
            request.method == "POST" and (request.path_info == "/lms/api/users/" or
            request.path_info.endswith("/reinvite/"))
        )):
            return finish(JsonResponse({"detail": "Email invitations and password resets are unavailable in this pilot."}, status=503))
        return finish(self.get_response(request))
