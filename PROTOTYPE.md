# Free synthetic LMS pilot (not the production stack)

This opt-in Render profile runs real LMS authentication, tenants, roles, courses,
quizzes and progress on an **isolated, synthetic company database**. It does
not grant accounts or skip existing permissions. No CRM or marketing routes
are part of this rollout. The hosted `app.vsph.in` Render rollout currently runs
this profile on a synthetic database; the full production stack uses
`lms_core.production_settings`.

## Runtime

Use the reviewed upstream commit, an existing free API and a same-region
company Key Value instance. Leave auto-deploy off. Do not add a worker,
keep-alive, paid service, or real student data.

| Variable | Value |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `lms_core.prototype_settings` |
| `LMS_SYNTHETIC_PILOT`, `DEBUG` | `1`, `False` respectively |
| `GUNICORN_CMD_ARGS` | `--config python:lms_core.prototype_gunicorn` |
| `ALLOWED_HOSTS` | `app.vsph.in` only |
| `FRONTEND_URL`, `BACKEND_PUBLIC_URL` | Both `https://app.vsph.in` (no trailing slash/path) |
| `SECRET_KEY`, `LMS_EDGE_TOKEN` | Separate randomly generated secrets (50+ and 32+ characters); token on trusted Worker and API only |
| `DATABASE_URL` | Secret URL of separate, approved PostgreSQL database, TLS mandatory; prefer verify-full |
| `LMS_PILOT_DB_HOST`, `LMS_PILOT_DB_NAME` | Independently confirm exact database hostname and database name against the intended new Neon branch |
| `REDIS_URL` | Dedicated internal Render Key Value URL (same region, no external access; enable internal auth) or authenticated TLS endpoint |
| `CELERY_BROKER_URL` | `memory://` (required by base import; pilot runs supported request-triggered tasks eagerly) |
| `AWS_EC2_METADATA_DISABLED`, `USE_S3`, `USE_AWS_SECRETS` | `true`, `False`, `False` by default; `USE_S3=True` enables private S3 media uploads (100 MB request cap) |
| `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME`, `AWS_S3_ACCESS_KEY_ID`, `AWS_S3_SECRET_ACCESS_KEY` | Required when `USE_S3=True`; private bucket credentials only |

**Edge:** build the frontend with `VITE_API_BASE_URL=/lms/api`. Serve compiled
SPA/assets at `/lms/`; proxy `/lms/api/*` unchanged (method, body, query,
Authorization, status). The Worker overwrites `X-LMS-Edge-Token` and
`X-LMS-Client-IP` from its secret and the provider-verified connecting IP,
respectively. Do not trust client-supplied values, follow upstream redirects
with credentials, or cache API responses. Backend normalizes the host and HTTPS
only after edge validation. Direct API and `/admin/`, application static and
media are inaccessible. The public process-only probe is `GET /lms/healthz`
(204); verify protected API and Redis separately. No Django admin static files
are needed for this SPA-only deployment; no Gunicorn static fallback.

## New, empty database bootstrap

1. Confirm independent database identity, a backup/restore plan, and the
   intended scope with the owner. Run the pinned image with bootstrap flags
   **absent**. On a fresh database the Gunicorn hook reports the pending
   migration count and migration-name plan digest, then exits before starting
   workers or writing schema. Review migrations in the immutable release.
2. Only after approval, set `LMS_PILOT_BOOTSTRAP=1` and
   `LMS_PILOT_BOOTSTRAP_PLAN=<matching SHA-256 from that image>` as an
   explicit one-time operation. No user, password, organization or sample is
   seeded. A separate transaction takes a PostgreSQL advisory lock across
   migration and validates host, database, public schema and absence of
   existing application relations. A nonempty unmarked database or an
   interrupted migration is refused by default, never reset.
3. Remove both bootstrap variables after success. On later cold starts the
   hook checks the installation marker and that no migrations are pending.
   Future schema changes require a separately reviewed upgrade. Disabling
   the pilot route rolls back traffic; it does not revert the schema.
4. Before exposing the route, test a protected endpoint without a token (401
   **through the edge**, 404 directly) and log in with an authorized synthetic
   account. A fresh DB has **no initial login**. Provision only via a separately
   authorized operator step, never by publishing reusable credentials.

## Adopt a dedicated, already initialized pilot

A new deployment can be given an LMS database whose schema was already
initialized by its authorized owner. Do not adopt CRM or real-student
databases. Confirm ownership, purpose, backups, and the exact host/database
pins first. If preflight shows zero pending migrations, the operator can
explicitly set `LMS_PILOT_ADOPT_EXISTING=1` **instead of** the bootstrap
variables. The release requires consistent, exact migration history and
catalog verification of the current LMS managed tables, required columns,
primary keys and per-field uniqueness. These are structural checks, not a
complete audit of all SQL semantics. No application rows are selected, no
tables are created or changed, and no accounts/passwords are changed.
A failure remains closed. Keep the adoption flag on later cold starts;
pending migrations always require separately reviewed upgrades.

## Password-change schema reconciliation

The official migration in upstream PR #25 recorded
`accounts.0010_user_must_change_password`, with a PostgreSQL
`boolean NOT NULL` column and no persistent database default. This is the
original migration source, not a replacement or duplicate. The Django model
default is false; existing flag values are not changed. A new empty database
applies the migration normally; an already initialized matching 138-migration
pilot is read-only adopted. The adoption guard requires the exact migration
history and observed column shape. Newly created users now remain pending
with an unusable password until they complete the existing one-time account
setup invitation at the canonical LMS password-setting path. The invitation
uses the verified mail provider; direct account creation refuses console or
dummy delivery. Previously issued temporary-password sessions remain supported.


A flagged account can authenticate only to change its password or log out;
a valid signed, one-time reset/invitation may also set the password and clear
the flag. Login returns no tenant/role data while the flag is active, and a
restricted token cannot later become a normal data-access token. Pilot
password binding requires prior sessions to sign in again and invalidates
tokens based on an old password. No existing account is marked or changed
by deployment.

## Optional Resend mail (off by default)

The free origin cannot reach standard SMTP ports. Use Resend's HTTPS API
through the existing email helper only; do not add SMTP or SES fallback.
Before enabling mail, the company owner must confirm `vsph.in` is **Verified**
in Resend and use a sending-only project API key scoped to that domain. DNS
records alone are not evidence that the provider has verified the domain.
Store the key only in Render secret environment settings.

| Variable | Value |
|---|---|
| `LMS_PILOT_EMAIL_ENABLED` | `1` only after approval and verification; omit or `0` to keep mail off |
| `RESEND_API_KEY` | Secret, domain-scoped sending permission |
| `DOMAIN`, `DEFAULT_FROM_EMAIL` | `vsph.in`, `noreply@vsph.in` |
| `LMS_PILOT_EMAIL_ALLOW_ALL_VALID_RECIPIENTS` | Default `0` (explicit list only); set `1` only with owner approval for broad LMS transactional mail |
| `LMS_PILOT_EMAIL_ALLOWED_RECIPIENTS` | Default mode: comma-separated approved mailboxes; broad mode: empty (do not use wildcards) |

Keep all secure pilot/edge/database settings. Media storage follows the
`USE_S3` setting above. Default delivery remains restricted to the explicit list. Broad delivery and a
nonempty list cannot be configured together. Broad delivery validates each
individual mailbox and only applies to existing LMS-authorized mail flows;
it adds no relay endpoint or scheduled send, and does not authorize importing
real student data under this incomplete hosting profile. The existing reset
and invitation credential-link code stays responsible for authentication,
expiry, and one-time token consumption. Resend acceptance is not proof of
inbox delivery. Password reset responses are uniform even on provider failure;
authorized invite/reinvite failure rolls back pending account/token changes.
The reset email uses the VSPH CRM's navy header/footer and table-based HTML
layout, plus a plaintext alternative. Turn off provider click/open tracking for
credential emails. Bulk-upload routes remain disabled; optional S3 media
uploads follow `USE_S3`.

Local and hosted tests use mocked HTTP only. After operator approval, test
one owner-controlled mailbox end to end, including link consumption, before
expanding delivery. Enable broad delivery only after owner approval,
canonical URL/verified domain checks and reviewing the intended recipient
scope. Existing auth, tenant rules and reset throttling are unchanged.
Current free quota is 100/day and 3,000/month per Resend team; do not enable
paid overages.

## Explicit schema upgrade

An initialized pilot never migrates automatically through the release hook.
After reviewing the migration and taking a backup, apply only the reviewed
change with the pilot environment, for example
`python manage.py migrate curriculum 0042_learningmaterial_content_file`,
then deploy the matching reviewed code. Deploying first fails closed because
preflight refuses pending migrations. Confirm preflight reports `pending=0`
and the adoption/schema guard passes before routing traffic. Keep
`LMS_PILOT_ADOPT_EXISTING=1` on an adopted database; do not replace it with
bootstrap variables.

For S3 media uploads in the Render pilot, apply the migration first, then set
`USE_S3=True` and the four `AWS_*` variables in the table above and redeploy.
Without `USE_S3=True`, the existing `NoMediaStorage` and `NoUploadHandler`
behavior is unchanged.

## Limitations

* Mail, including password reset and invitations, is unavailable unless the
  above opt-in is configured. No reset links or tokens are logged. With
  `USE_S3=False` there is no S3, media URL or file upload support; with
  `USE_S3=True` approved uploads go to the private bucket and API responses
  return short-lived signed URLs. Database-only operations and fileless forms
  keep their normal permissions.
* Jobs dispatched by a request run inline. There is no durable queue, independent
  worker or periodic analytics scheduler. Large or long-running jobs are not
  supported. Redis errors fail closed for authentication throttling.
* Free compute sleeps and shares workspace hours. Do not promise availability
  or use a keep-alive that can exhaust the CRM's allowance.
