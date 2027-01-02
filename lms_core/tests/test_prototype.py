# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Synthetic, no external credentials: test the HTTP boundary and real WSGI path."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "testing-edge-0123456789abcdefghijklmno"
ENV = {
    "DJANGO_SETTINGS_MODULE": "lms_core.prototype_settings", "LMS_SYNTHETIC_PILOT": "1",
    "LMS_EDGE_TOKEN": TOKEN, "SECRET_KEY": "synthetic-Django-dev-test-" * 3,
    "DEBUG": "False", "AWS_EC2_METADATA_DISABLED": "true", "USE_S3": "False",
    "ALLOWED_HOSTS": "app.vsph.in", "FRONTEND_URL": "https://app.vsph.in",
    "BACKEND_PUBLIC_URL": "https://app.vsph.in", "CELERY_BROKER_URL": "memory://",
    "REDIS_URL": "redis://red-synthetic:6379/0", "LMS_PILOT_DB_HOST": "127.0.0.1",
    "LMS_PILOT_DB_NAME": "synthetic_only", "DATABASE_URL":
    "postgresql://synthetic:synthetic@127.0.0.1:9/synthetic_only?sslmode=require",
}


def run(code, **overrides):
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**ENV, **overrides},
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("key,value", [
    ("LMS_SYNTHETIC_PILOT", "0"), ("LMS_EDGE_TOKEN", ""), ("DEBUG", "True"),
    ("ALLOWED_HOSTS", "*"), ("SECRET_KEY", "django-insecure-shared"),
    ("FRONTEND_URL", "http://localhost"), ("LMS_PILOT_DB_NAME", "crm"),
    ("REDIS_URL", "redis://external.example.org:6379"),
])
def test_pilot_refuses_unsafe_config(key, value):
    result = run("import lms_core.prototype_settings", **{key: value})
    assert result.returncode != 0
    assert key in result.stderr


def test_pilot_optional_s3_media_uploads():
    code = """
import django
django.setup()
from django.conf import settings
assert settings.USE_S3
assert settings.STORAGES['default']['BACKEND'].endswith('S3Boto3Storage')
assert settings.FILE_UPLOAD_HANDLERS != ['lms_core.prototype.NoUploadHandler']
assert settings.AWS_DEFAULT_ACL is None
assert settings.PILOT_MAX_REQUEST_BYTES == 100 * 1024 * 1024
"""
    result = run(
        code,
        USE_S3="True",
        AWS_S3_ACCESS_KEY_ID="synthetic",
        AWS_S3_SECRET_ACCESS_KEY="synthetic",
        AWS_STORAGE_BUCKET_NAME="lms-test-only",
    )
    assert result.returncode == 0, result.stderr


def test_pilot_s3_multipart_accepts_large_file():
    code = """
import django
django.setup()
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import JsonResponse
from django.test import RequestFactory
from rest_framework.test import APIRequestFactory
from lms_core.prototype import PilotBoundary
size = 2 * 1024 * 1024
assert settings.DATA_UPLOAD_MAX_MEMORY_SIZE == 1024 * 1024
assert settings.PILOT_MAX_REQUEST_BYTES == 100 * 1024 * 1024
request = APIRequestFactory().post('/lms/api/test/', {
    'title': 'Lesson',
    'learning_material_content_file': SimpleUploadedFile(
        'lesson.mp4', b'x' * size, content_type='video/mp4'),
}, format='multipart')
assert int(request.META['CONTENT_LENGTH']) > settings.DATA_UPLOAD_MAX_MEMORY_SIZE
assert request.POST['title'] == 'Lesson'
assert request.FILES['learning_material_content_file'].size == size
edge = {'HTTP_X_LMS_EDGE_TOKEN': settings.LMS_EDGE_TOKEN, 'HTTP_X_LMS_CLIENT_IP': '2001:db8::1'}
def view(_request):
    return JsonResponse({'ok': True})
allowed = RequestFactory().generic('POST', '/lms/api/test/', data=b'',
    content_type='multipart/form-data; boundary=x', CONTENT_LENGTH=str(size), **edge)
assert PilotBoundary(view)(allowed).status_code == 200
blocked = RequestFactory().generic('POST', '/lms/api/test/', data=b'',
    content_type='multipart/form-data; boundary=x',
    CONTENT_LENGTH=str(100 * 1024 * 1024 + 1), **edge)
assert PilotBoundary(view)(blocked).status_code == 413
"""
    result = run(
        code,
        USE_S3="True",
        AWS_S3_ACCESS_KEY_ID="synthetic",
        AWS_S3_SECRET_ACCESS_KEY="synthetic",
        AWS_STORAGE_BUCKET_NAME="lms-test-only",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("key,value", [
    ("AWS_S3_ACCESS_KEY_ID", ""),
    ("AWS_S3_SECRET_ACCESS_KEY", ""),
    ("AWS_STORAGE_BUCKET_NAME", ""),
    ("AWS_S3_REGION_NAME", ""),
])
def test_pilot_s3_requires_credentials(key, value):
    env = {
        "USE_S3": "True",
        "AWS_S3_ACCESS_KEY_ID": "synthetic",
        "AWS_S3_SECRET_ACCESS_KEY": "synthetic",
        "AWS_STORAGE_BUCKET_NAME": "lms-test-only",
    }
    env[key] = value
    result = run("import lms_core.prototype_settings", **env)
    assert result.returncode != 0
    assert key in result.stderr


def test_pilot_wsgi_boundary_and_configuration():
    result = run("""
import django
django.setup()
from django.conf import settings
from django.test import Client, RequestFactory
from django.http import JsonResponse
from django.urls import resolve
from lms_core.prototype import PilotBoundary
from lms_core.email_utils import send_html_email_via_ses, EmailDeliveryError
from django.core.files.storage import default_storage
from lms_core.prototype import PilotMediaUnavailable
assert settings.CORS_ALLOWED_ORIGINS == settings.CSRF_TRUSTED_ORIGINS == ["https://app.vsph.in"]
assert settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE
assert settings.SESSION_COOKIE_PATH == settings.CSRF_COOKIE_PATH == "/lms/"
assert not settings.CACHES['default']['OPTIONS']['IGNORE_EXCEPTIONS']
assert settings.CELERY_TASK_ALWAYS_EAGER and settings.CELERY_BROKER_URL == 'memory://'
try:
    send_html_email_via_ses(subject='', text_body='', html_body='', recipient_list=[])
except EmailDeliveryError:
    pass
else:
    raise AssertionError("Pilot attempted mail")
try:
    default_storage.url('not-available')
except PilotMediaUnavailable:
    pass
else:
    raise AssertionError("Pilot exposed media URL")
# This isolated unit exercise has no database; the release integration uses real Postgres.
from django.db import connection
assert connection.settings_dict['ATOMIC_REQUESTS']
connection.settings_dict['ATOMIC_REQUESTS'] = False
client = Client(HTTP_HOST='vsph-lms-api.onrender.com')
headers = dict(HTTP_X_LMS_EDGE_TOKEN=settings.LMS_EDGE_TOKEN, HTTP_X_LMS_CLIENT_IP='2001:db8::1')
assert client.get('/lms/healthz').status_code == 204
assert client.post('/lms/healthz').status_code == 404
assert client.get('/lms/api/users/', HTTP_X_FORWARDED_HOST='app.vsph.in').status_code == 404
assert client.get('/lms/api/users/', HTTP_X_LMS_EDGE_TOKEN=settings.LMS_EDGE_TOKEN).status_code == 400
assert client.get('/lms/api/users/', **headers).status_code == 401
assert client.get('/lms/media/x', **headers).status_code == 404
assert client.get('/admin/', **headers).status_code == 404
assert client.post('/lms/api/auth/forgot-password/', **headers).status_code == 503
assert client.post('/lms/api/users/', **headers).status_code == 503
assert client.get('/lms/api/users/', HTTP_ORIGIN='http://localhost:5173', **headers).status_code == 403
captured = {}
def receive(req):
    captured.update(ip=req.META['HTTP_X_FORWARDED_FOR'], host=req.get_host(), https=req.is_secure())
    return JsonResponse({})
req = RequestFactory().get('/lms/api/quizzes/1/submit/', HTTP_X_FORWARDED_FOR='untrusted', **headers)
assert PilotBoundary(receive)(req)['Cache-Control'] == 'private, no-store'
assert captured == dict(ip='2001:db8::1', host='app.vsph.in', https=True)
# These database-backed workflows stay in Django, with their original authorization.
for path in ('/lms/api/nodes/1/complete/','/lms/api/quizzes/1/submit/','/lms/api/organizations/1/courses/'):
    assert client.post(path, data={}, content_type='application/json', **headers).status_code == 401
""")
    assert result.returncode == 0, result.stderr


def test_gunicorn_loads_pilot_hook_from_environment():
    import shutil
    binary = shutil.which("gunicorn", path=str(Path(sys.executable).parent))
    assert binary
    result = subprocess.run([binary, "--print-config", "--workers", "1", "lms_core.wsgi:application"],
                            cwd=ROOT, env={**ENV, "PATH": os.environ["PATH"],
                            "GUNICORN_CMD_ARGS": "--config python:lms_core.prototype_gunicorn"},
                            text=True, capture_output=True, timeout=90)
    assert result.returncode == 0, result.stderr
    assert "on_starting" in result.stdout and "prototype_gunicorn" in result.stdout
