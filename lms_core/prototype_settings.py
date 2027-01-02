# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Free, synthetic company pilot. Never use this profile for a production LMS."""
import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import EmailValidator

from . import settings as base
from .settings import *  # noqa: F403


def require(ok, name):
    if not ok:
        raise ImproperlyConfigured(f"Pilot requires valid {name}")


PUBLIC_ORIGIN = "https://app.vsph.in"
require(os.getenv("LMS_SYNTHETIC_PILOT") == "1", "LMS_SYNTHETIC_PILOT")
require(not base.DEBUG, "DEBUG=False")
require(len(base.SECRET_KEY) >= 50 and len(set(base.SECRET_KEY)) >= 5
        and not base.SECRET_KEY.startswith("django-insecure-"), "SECRET_KEY")
LMS_EDGE_TOKEN = os.environ.get("LMS_EDGE_TOKEN", "")
require(len(LMS_EDGE_TOKEN) >= 32 and LMS_EDGE_TOKEN.isascii()
        and len(set(LMS_EDGE_TOKEN)) >= 5 and LMS_EDGE_TOKEN != base.SECRET_KEY, "LMS_EDGE_TOKEN")
require(base.ALLOWED_HOSTS == ["app.vsph.in"], "ALLOWED_HOSTS")
require(base.FRONTEND_URL == base.BACKEND_PUBLIC_URL == PUBLIC_ORIGIN, "FRONTEND_URL/BACKEND_PUBLIC_URL")
require(not base.CORS_ALLOW_ALL_ORIGINS, "CORS_ALLOW_ALL_ORIGINS")
db = base.DATABASES["default"]
require(db["ENGINE"] == "django.db.backends.postgresql" and
        all(db.get(k) for k in ("HOST", "NAME", "USER", "PASSWORD")) and
        db.get("OPTIONS", {}).get("sslmode") in ("require", "verify-full"), "DATABASE_URL with TLS")
# These two independent pins are mandatory for the first database bootstrap.
# They are checked on every later startup, too.
require(db["HOST"] == os.getenv("LMS_PILOT_DB_HOST") and
        db["NAME"] == os.getenv("LMS_PILOT_DB_NAME"), "LMS_PILOT_DB_HOST/LMS_PILOT_DB_NAME")
redis = urlsplit(base.CACHES["default"]["LOCATION"])
require(bool(redis.hostname) and ((redis.scheme == "rediss" and redis.password) or
        (redis.scheme == "redis" and "." not in redis.hostname and redis.hostname.startswith("red-"))),
        "REDIS_URL (managed internal or TLS cache)")
require(not base.env.bool("USE_AWS_SECRETS", default=False), "USE_AWS_SECRETS=False")
require(os.getenv("AWS_EC2_METADATA_DISABLED", "").lower() == "true", "AWS_EC2_METADATA_DISABLED=true")
if base.USE_S3:
    require(bool(base.AWS_ACCESS_KEY_ID), "AWS_S3_ACCESS_KEY_ID")
    require(bool(base.AWS_SECRET_ACCESS_KEY), "AWS_S3_SECRET_ACCESS_KEY")
    require(bool(base.AWS_STORAGE_BUCKET_NAME), "AWS_STORAGE_BUCKET_NAME")
    require(bool(base.AWS_S3_REGION_NAME), "AWS_S3_REGION_NAME")
    AWS_DEFAULT_ACL = None

SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = "/lms/"
CORS_ALLOWED_ORIGINS = CSRF_TRUSTED_ORIGINS = [PUBLIC_ORIGIN]
CORS_ALLOW_PRIVATE_NETWORK = False
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False
REST_FRAMEWORK = {**base.REST_FRAMEWORK, "NUM_PROXIES": 1}
# A temporary-password token must not become a normal token after rotation.
# This intentionally invalidates pilot JWTs minted before password binding.
SIMPLE_JWT = {**base.SIMPLE_JWT, "CHECK_REVOKE_TOKEN": True}
MIDDLEWARE = ["lms_core.prototype.PilotBoundary", *base.MIDDLEWARE]
DJANGO_REDIS_IGNORE_EXCEPTIONS = False
CACHES = {"default": {**base.CACHES["default"], "OPTIONS": {
    **base.CACHES["default"]["OPTIONS"], "IGNORE_EXCEPTIONS": False,
    "SOCKET_CONNECT_TIMEOUT": 3, "SOCKET_TIMEOUT": 3,
}}}
DATABASES = {"default": {**db, "ATOMIC_REQUESTS": True}}
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
LMS_RESEND_ENABLED = os.getenv("LMS_PILOT_EMAIL_ENABLED", "0") == "1"
LMS_EMAIL_DISABLED = not LMS_RESEND_ENABLED
LMS_EMAIL_PROVIDER = "resend" if LMS_RESEND_ENABLED else "disabled"
if LMS_RESEND_ENABLED:
    RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
    require(RESEND_API_KEY.startswith("re_") and len(RESEND_API_KEY) >= 20, "RESEND_API_KEY")
    require(os.getenv("DOMAIN") == "vsph.in", "DOMAIN=vsph.in")
    require(base.DEFAULT_FROM_EMAIL == "noreply@vsph.in", "DEFAULT_FROM_EMAIL=noreply@vsph.in")
    recipient_mode = os.getenv("LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS", "0")
    require(recipient_mode in ("0", "1"), "LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS")
    LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS = recipient_mode == "1"
    raw_recipients = os.getenv("LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS", "")
    LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS = frozenset(
        address.strip().casefold() for address in raw_recipients.split(",") if address.strip()
    )
    if LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS:
        require(not raw_recipients.strip(),
                "LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS=1 with empty LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS")
    else:
        require(bool(LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS), "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS")
    validate_public_email = EmailValidator(allowlist=[])
    for address in LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS:
        require(len(address) <= 254 and not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in address),
                "LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS")
        try:
            validate_public_email(address)
        except ValidationError:
            raise ImproperlyConfigured("Pilot requires valid LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS") from None
if not base.USE_S3:
    STORAGES = {**base.STORAGES, "default": {"BACKEND": "lms_core.prototype.NoMediaStorage"}}
    FILE_UPLOAD_HANDLERS = ["lms_core.prototype.NoUploadHandler"]
PILOT_MAX_REQUEST_BYTES = 100 * 1024 * 1024 if base.USE_S3 else 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
# Only small real-time jobs run, after database commit. No queued/scheduled delivery.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
CELERY_BEAT_SCHEDULE = {}
