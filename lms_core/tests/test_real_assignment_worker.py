# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Opt-in integration: real Redis broker and independent Celery process."""

from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import os
import subprocess
import sys
import time
import uuid

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import (
    Assessment, AssignmentSubmission, Course, Module, Node, StudentNodeProgress,
    NEEDS_MANUAL_REVIEW,
)
from curriculum.tasks import auto_evaluate_submission
from lms_core.celery import app
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember


@pytest.mark.skipif(os.environ.get("RUN_LOCAL_BROKER_INTEGRATION") != "1",
                    reason="Requires opt-in local PostgreSQL and Redis integration services")
@pytest.mark.django_db(transaction=True)
def test_actual_worker_grades_committed_assignment(settings, tmp_path):
    """HTTP 202 must progress through the actual queue, including duplicate delivery."""
    database = connection.settings_dict
    broker_url = os.environ.get("CELERY_BROKER_URL", "")
    loopback_hosts = {"localhost", "127.0.0.1", "::1"}
    assert not settings.USE_S3, "Integration test must not use remote storage"
    assert database["HOST"] in loopback_hosts, "Integration test requires local database"
    assert database["NAME"].startswith("test_"), "Integration test requires Django test database"
    broker = urlsplit(broker_url)
    assert broker.scheme == "redis" and broker.hostname in loopback_hosts, "Integration test requires local Redis"
    assert broker.username is None and broker.password is None, "Use an isolated test Redis"
    # The subprocess has no pytest fixture, so explicitly point it at the already
    # migrated test database and disable all live provider services/configuration.
    db_url = os.environ.get("DATABASE_URL")
    if db_url:
        parts = urlsplit(db_url)
        worker_db = urlunsplit(parts._replace(path=f"/{database['NAME']}"))
    else:
        from urllib.parse import quote
        address = database["HOST"]
        if ":" in address:
            address = f"[{address}]"
        user = quote(database["USER"], safe="")
        password = quote(database["PASSWORD"], safe="")
        worker_db = f"postgresql://{user}:{password}@{address}:{database['PORT'] or '5432'}/{database['NAME']}"
    assert urlsplit(worker_db).hostname in loopback_hosts
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "DJANGO_SETTINGS_MODULE": "lms_core.settings",
        "SECRET_KEY": "integration-test-secret-not-used-in-production",
        "DEBUG": "False",
        "ALLOWED_HOSTS": "localhost,127.0.0.1,testserver",
        "USE_AWS_SECRETS": "False",
        "USE_S3": "False",
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_ENDPOINT_URL_SES": "http://127.0.0.1:9",
        "AWS_ACCESS_KEY_ID": "localtest",
        "AWS_SECRET_ACCESS_KEY": "localtest",
        "AWS_SES_ACCESS_KEY_ID": "localtest",
        "AWS_SES_SECRET_ACCESS_KEY": "localtest",
        "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
        "DATABASE_URL": worker_db,
        "REDIS_URL": broker_url,
        "CELERY_BROKER_URL": broker_url,
        "CELERY_TASK_ALWAYS_EAGER": "False",
        "CELERY_RESULT_BACKEND": "django-db",
    }
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_BROKER_URL = broker_url
    settings.CELERY_RESULT_BACKEND = "django-db"
    queue = "assignment-smoke-" + uuid.uuid4().hex
    worker_name = queue + "@localhost"
    old_config = {k: app.conf[k] for k in ("task_always_eager", "task_default_queue", "broker_url")}
    app.conf.update(task_always_eager=False, task_default_queue=queue, broker_url=broker_url)
    assert not app.conf.task_always_eager

    # Synthetic tenant and enrollment committed in the transaction-enabled test DB.
    org = Organization.objects.create(name="Worker Smoke Org", slug="worker-smoke-org")
    course = Course.objects.create(organization=org, title="Worker Smoke", status="Published")
    module = Module.objects.create(course=course, title="Module")
    node = Node.objects.create(module=module, title="MCQ", sequence_order=1)
    file_node = Node.objects.create(module=module, title="File review", sequence_order=2)
    mcq = Assessment.objects.create(
        node=node, assignment_type="MCQ", prompt="Select one",
        expected_answer_schema={"points": 10, "correct_option_id": 1}, passing_score_percentage=50,
    )
    file_assessment = Assessment.objects.create(node=file_node, assignment_type="FileUpload", prompt="Submit evidence")
    student = User.objects.create_user(email="worker-smoke@example.test", password=uuid.uuid4().hex)
    today = timezone.localdate()
    batch = Batch.objects.create(organization=org, name="Batch", start_date=today-timedelta(days=1), end_date=today+timedelta(days=30))
    batch.courses.add(course)
    BatchStudent.objects.create(batch=batch, student=student, course=course)
    member = OrganizationMember.objects.get(user=student, organization=org)
    client = APIClient()
    client.force_authenticate(user=student)

    log_path = tmp_path / "worker.log"
    def wait_for_status(assessment, expected, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert worker.poll() is None, log_path.read_text()
            submission = AssignmentSubmission.objects.get(assessment=assessment, student=member)
            if submission.status == expected:
                return submission
            assert submission.status == "Pending", f"Expected {expected}, got {submission.status}"
            time.sleep(.2)
        pytest.fail(f"Submission remains {submission.status}; worker output:\n{log_path.read_text()}")

    with log_path.open("w") as log:
        worker = None
        try:
            worker = subprocess.Popen(
                [sys.executable, "-m", "celery", "-A", "lms_core", "worker", "--pool=solo",
                 "--concurrency=1", "--without-gossip", "--without-mingle", "--without-heartbeat",
                 "--hostname", worker_name, "--queues", queue, "--loglevel=INFO"],
                cwd=Path(__file__).resolve().parents[2], env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                assert worker.poll() is None, log_path.read_text()
                if app.control.ping(timeout=.5, destination=[worker_name]):
                    break
                time.sleep(.2)
            else:
                pytest.fail(f"Worker never became ready:\n{log_path.read_text()}")

            response = client.post(reverse("assignment-submission", kwargs={"node_id": node.pk}), {"payload": {"selected_option_id": 1}}, format="json")
            assert response.status_code == 202, response.data
            submission = wait_for_status(mcq, "Graded")
            assert submission.awarded_score == 100
            assert StudentNodeProgress.objects.filter(student=member, node=node, status="Completed").exists()
            graded_at = submission.graded_at

            # Same submission delivered again from a real queue must not re-grade.
            auto_evaluate_submission.apply_async(args=[submission.pk], queue=queue).get(timeout=25)
            submission.refresh_from_db()
            assert submission.graded_at == graded_at and submission.awarded_score == 100 and submission.status == "Graded"

            response = client.post(reverse("assignment-submission", kwargs={"node_id": file_node.pk}), {"payload": {}}, format="json")
            assert response.status_code == 202, response.data
            pending_review = wait_for_status(file_assessment, NEEDS_MANUAL_REVIEW)
            assert pending_review.awarded_score is None
            assert not StudentNodeProgress.objects.filter(student=member, node=file_node, status="Completed").exists()
        finally:
            if worker is not None:
                worker.terminate()
                try:
                    worker.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=5)
            try:
                with app.connection_for_write() as conn:
                    with conn.channel() as channel:
                        channel.queue_delete(queue=queue)
            finally:
                app.conf.update(**old_config)
