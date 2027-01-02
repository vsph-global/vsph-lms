# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Opt-in: run the actual pilot release hook against a fresh, loopback-only PostgreSQL.

Run with LMS_TEST_LOCAL_PG_PORT set to a disposable local server port. Creates
and removes only a randomly named local test database; never consumes DATABASE_URL.
"""
import os
import subprocess
import sys
import uuid

import pytest

from lms_core.tests.test_prototype import ENV, ROOT


@pytest.mark.skipif(not os.getenv("LMS_TEST_LOCAL_PG_PORT"), reason="requires explicitly opted-in local PostgreSQL")
def test_empty_bootstrap_and_lock():
    import psycopg2
    from psycopg2 import sql

    port = int(os.environ["LMS_TEST_LOCAL_PG_PORT"])
    db = "test_lms_pilot_" + uuid.uuid4().hex
    kwargs = dict(host="127.0.0.1", port=port, user=os.getenv("LMS_TEST_LOCAL_PG_USER", "postgres"),
                  password=os.getenv("LMS_TEST_LOCAL_PG_PASSWORD", "postgres"), dbname="postgres", connect_timeout=2)
    control = psycopg2.connect(**kwargs)
    control.autocommit = True
    with control.cursor() as cur:
        cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
    from urllib.parse import quote
    uri = f"postgresql://{quote(kwargs['user'], safe='')}:{quote(kwargs['password'], safe='')}@127.0.0.1:{port}/{db}?sslmode=require"
    env = {**ENV, "LMS_PILOT_DB_NAME": db, "DATABASE_URL": uri}
    try:
        result = subprocess.run([sys.executable, "-c", _RELEASE_SCENARIOS], cwd=ROOT, env=env,
                                capture_output=True, timeout=150, text=True)
        assert result.returncode == 0, result.stderr
    finally:
        with control.cursor() as cur:
            cur.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(db)))
        control.close()


_RELEASE_SCENARIOS = """
import os
import django
django.setup()
from django.db import connection
from django.conf import settings
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from lms_core.prototype_release import check_database, PilotReleaseError, LOCK_KEY
# Local fixture is initialized without TLS and cannot be addressed remotely.
assert connection.settings_dict['HOST'] == '127.0.0.1'
assert connection.settings_dict['NAME'].startswith('test_lms_pilot_')
connection.settings_dict['OPTIONS'] = {'sslmode': 'disable'}
expected_migrations = len(MigrationExecutor(connection).loader.graph.nodes)
messages=[]
def report(fmt, *args):
    messages.append(fmt % args)
def denied(message):
    try:
        check_database(report)
    except PilotReleaseError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError("Unexpectedly approved the database")
denied('bootstrap is off')
digest = messages[-1].split('plan=')[1]
with connection.cursor() as cur:
    cur.execute("SELECT to_regclass('public.django_migrations')")
    assert cur.fetchone()[0] is None
os.environ['LMS_PILOT_BOOTSTRAP'] = '1'
os.environ['LMS_PILOT_BOOTSTRAP_PLAN'] = 'wrong'
denied('bootstrap is off')
os.environ['LMS_PILOT_BOOTSTRAP_PLAN'] = digest
with connection.cursor() as cur:
    cur.execute('CREATE TABLE non_lms_marker(i integer)')
    denied('not an empty')
    cur.execute('DROP TABLE non_lms_marker')
    cur.execute('SELECT pg_advisory_lock(%s)', [LOCK_KEY])
    denied('busy')
    cur.execute('SELECT pg_advisory_unlock(%s)', [LOCK_KEY])
check_database(report)
assert any('initialized' in m for m in messages)
with connection.cursor() as cur:
    cur.execute("SELECT COUNT(*) FROM django_migrations")
    assert cur.fetchone()[0] == expected_migrations
    cur.execute("SELECT data_type, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='accounts_user' AND column_name='must_change_password'")
    assert cur.fetchone() == ('boolean', 'NO', None)
del os.environ['LMS_PILOT_BOOTSTRAP']
check_database(report)
assert 'pending=0' in messages[-1]
del os.environ['LMS_PILOT_BOOTSTRAP_PLAN']
# Simulate an initialized LMS from its owner, not a database created by this
# release. Fixture-only catalog mutation; adoption itself must not write.
with connection.cursor() as cur:
    cur.execute('DROP TABLE vsph_lms_synthetic_pilot_v1')
denied('not an empty')
os.environ['LMS_PILOT_ADOPT_EXISTING'] = '1'
os.environ['LMS_PILOT_BOOTSTRAP'] = '1'
denied('mutually exclusive')
del os.environ['LMS_PILOT_BOOTSTRAP']
check_database(report)
assert 'schema verified:' in messages[-1] and 'no changes' in messages[-1]
# Simulate a drifted column on the disposable, externally initialized schema.
with connection.cursor() as cur:
    cur.execute("ALTER TABLE accounts_user ALTER COLUMN must_change_password SET DEFAULT FALSE")
denied('password-change column')
with connection.cursor() as cur:
    cur.execute("ALTER TABLE accounts_user ALTER COLUMN must_change_password DROP DEFAULT")
check_database(report)
with connection.cursor() as cur:
    cur.execute("SELECT to_regclass('public.vsph_lms_synthetic_pilot_v1')")
    assert cur.fetchone()[0] is None
    cur.execute("INSERT INTO django_migrations (app,name,applied) VALUES ('test_unknown','9999',now())")
denied('history differs')
with connection.cursor() as cur:
    cur.execute("DELETE FROM django_migrations WHERE app='test_unknown'")
    cur.execute("ALTER TABLE django_session RENAME COLUMN session_data TO test_missing")
denied('application columns')
with connection.cursor() as cur:
    cur.execute("ALTER TABLE django_session RENAME COLUMN test_missing TO session_data")
    cur.execute("ALTER TABLE django_session DROP CONSTRAINT django_session_pkey")
denied('primary keys')
with connection.cursor() as cur:
    cur.execute("ALTER TABLE django_session ADD PRIMARY KEY (session_key)")
check_database(report)
assert 'schema verified:' in messages[-1]
from django.contrib.auth import get_user_model
assert get_user_model().objects.count() == 0
# No real data/accounts needed; DB-backed Django request through pilot ingress.
client = Client(HTTP_HOST='vsph-lms-api.onrender.com', HTTP_X_LMS_EDGE_TOKEN=settings.LMS_EDGE_TOKEN,
                HTTP_X_LMS_CLIENT_IP='127.0.0.1')
assert client.get('/lms/api/users/').status_code == 401
assert client.post('/lms/api/quizzes/1/submit/', data={}, content_type='application/json').status_code == 401
# The external schema may already contain a flagged user. Read-only adoption
# must preserve their flag and must not magically enable old-password JWTs.
from django.test import override_settings
User = get_user_model()
actor = User.objects.create_superuser(email='operator@fixture.test', password='Temporary-fixture-pass-123')
with override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                          'LOCATION': 'pilot-password-gate'}}):
    def login(password):
        return client.post('/lms/api/auth/login/', {'email': actor.email, 'password': password},
                           content_type='application/json')
    def protected(token):
        return client.get('/lms/api/users/', HTTP_AUTHORIZATION='Bearer '+token)
    before = login('Temporary-fixture-pass-123')
    assert before.status_code == 200
    original_token = before.json()['access']
    assert protected(original_token).status_code == 200
    actor.must_change_password = True
    actor.save(update_fields=['must_change_password'])
    check_database(report)
    actor.refresh_from_db()
    assert actor.must_change_password
    assert protected(original_token).status_code == 403
    restricted = login('Temporary-fixture-pass-123').json()['access']
    assert protected(restricted).status_code == 403
    changed = client.post('/lms/api/auth/change-password/',
        {'current_password': 'Temporary-fixture-pass-123', 'new_password': 'Fresh-fixture-pass-456',
         'confirm_password': 'Fresh-fixture-pass-456'}, content_type='application/json',
         HTTP_AUTHORIZATION='Bearer '+restricted)
    assert changed.status_code == 200
    assert protected(original_token).status_code == 401
    assert protected(restricted).status_code == 401
    assert protected(login('Fresh-fixture-pass-456').json()['access']).status_code == 200
# A reconstructed VideoProgress migration must be accepted by the real
# adoption guard and preserve pre-existing progress rows.
from django.db import IntegrityError, transaction
from curriculum.models import Course, Module, Node, VideoProgress
from organizations.models import Organization, OrganizationMember
from rbac.models import Role
student = User.objects.create_user(email='student@fixture.test', password='Fixture-only-pass-123')
org = Organization.objects.create(name='Fixture organization', contact_email='org@fixture.test')
role, _ = Role.objects.get_or_create(name='student')
membership = OrganizationMember.objects.create(user=student, organization=org, role=role)
course = Course._base_manager.create(organization=org, title='Fixture course')
module = Module.objects.create(course=course, title='Fixture module')
nodes = [Node.objects.create(module=module, title=f'Fixture node {i}') for i in (1, 2)]
fields = dict(student=membership, watch_seconds=5.0, completion_percentage=50.0,
              last_position_seconds=5.0, video_duration_seconds=10.0, is_completed=False)
for node in nodes:
    VideoProgress._base_manager.create(node=node, **fields)
try:
    with transaction.atomic():
        VideoProgress._base_manager.create(node=nodes[0], **fields)
except IntegrityError:
    pass
else:
    raise AssertionError("Duplicate active student/node progress admitted")

def progress_snapshot():
    with connection.cursor() as cur:
        cur.execute("SELECT * FROM curriculum_videoprogress ORDER BY id")
        return cur.fetchall()

before = progress_snapshot()
assert len(before) == 2
executor = MigrationExecutor(connection)
assert set(executor.loader.applied_migrations) == set(executor.loader.graph.nodes)
assert ('curriculum', '0041_videoprogress') in executor.loader.applied_migrations
assert ('curriculum', '0042_learningmaterial_content_file') in executor.loader.applied_migrations
check_database(report)
assert 'schema verified:' in messages[-1] and 'no changes' in messages[-1]
assert progress_snapshot() == before
connection.close()
"""
