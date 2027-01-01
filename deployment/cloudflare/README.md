# LMS Cloudflare gateway

This directory brings the existing path-scoped LMS Worker into source control.
Its entrypoint is `lms-gateway.mjs`. It retains the deployed Worker name
`vsph-lms-edge-pilot`, route and asset layout, compatibility date 2025-10-01
with no compatibility flags, the existing `ASSETS` binding and the existing
private `LMS_EDGE_TOKEN` secret binding. Do not create a new Worker, change
the host/route, rotate the token implicitly, or switch to a paid plan.

Only three exact LMS API paths support the product's optional portal sign-in.
They forward the one cookie required by the current step (or none at start),
with no root portal, CRM, Django session or CSRF cookie forwarding.
Redirects are restricted to the known same-origin broker authorization URL
and clean LMS finish route. Only the two short-lived, host-only, path-scoped
binding cookies can be returned, with Secure, HttpOnly and SameSite=Lax.
All three paths and the finish document are private, no-store, no-referrer.
The normal LMS JWT API and asset handling are unchanged.

## Verify before release

From this directory with Node 22.22.2 or compatible:

```sh
npm ci
npm test
```

The tests exercise the request/response boundary and the actual local Workers
runtime at the live compatibility date. All upstream responses and secrets
are synthetic. They are not an enabled real-account SSO acceptance test.
The lockfile also pins the patched WebSocket dependency used by Miniflare;
it is test tooling only and is not bundled into the Worker.

Before any deployment, compare the live Worker version and bindings with
this entrypoint, retain the previous version for rollback, and verify the
current frontend assets and existing route. Upload a staged version with the
same assets and inherited secret binding, then deploy only that version.
Verify ordinary protected API denial, login and preview pages, and direct
origin access protection while LMS SSO is still disabled. Confirm that the
disabled handoff returns 403 and the finish route serves HTML without caching.

**Before enabling SSO**, verify that Cloudflare and Render request logs do
not retain the callback query (code/state) or sensitive request/response
headers or token exchange bodies. Complete the explicit native/user/tenant
mapping and paired broker configuration described in [PORTAL_SSO.md](../../PORTAL_SSO.md).
Use only a separately authorized, eligible test account to verify the first
real browser flow. The gateway does not provision, grant or approve access.
If the new flow fails, disable SSO before restoring the prior Worker version;
the ordinary password and JWT login path must continue to function.

## Optional organization-main automatic frontend deployments

The `CI` GitHub Actions workflow can deploy the existing
`vsph-lms-edge-pilot` Worker only after the **same** official `vsph-global/vsph-lms` main-push CI
run passes its required jobs. This is opt-in. Forks, pull requests, feature
branches and older commits cannot deploy. Configure the following as the
repository/account owner; do not put credentials into source or chat:

1. Review the workflow and merge it into organization `main`. In GitHub
   Settings → Environments, create `cloudflare-frontend-production` and
   restrict deployment branches to `main`. Where desired, require a reviewer
   for the first deployment, then remove that requirement for automatic
   deployment after verification. Do not change the account's paid plan.
2. In Cloudflare, verify the existing Worker and account IDs. Create a separate
   expiring API token for that exact Worker, using
   [Individual Worker Editor](https://developers.cloudflare.com/workers/authorization/workers/)
   and only the required permission to read/version/upload/deploy the existing
   Worker. Do not grant account-wide Workers administration, route/DNS write,
   KV/R2 write or access to sibling applications. Cloudflare's asset-upload
   endpoint still documents legacy account-level permission names; the actual
   narrowly scoped token must be validated during the first approved deploy.
   If Cloudflare refuses an asset upload, keep the workflow disabled and ask
   the account owner to resolve the scope. Do not broaden the token by default.
3. In that GitHub environment set variables `CLOUDFLARE_ACCOUNT_ID` and
   `CLOUDFLARE_WORKER_ID` to the verified IDs, and secret
   `CLOUDFLARE_WORKER_API_TOKEN` to the token. These are independent per
   repository. The runtime secret (if any) remains in the existing Cloudflare
   Worker; never copy it into GitHub. Restrict access to the production environment.
4. In GitHub Settings → Secrets and variables → Actions → Variables, set
   **repository variable** `CLOUDFLARE_FRONTEND_AUTO_DEPLOY` = `true` only when
   all three items above are complete. Re-run all jobs for the current main
   push (or let the next reviewed main push run). Leave Native Cloudflare
   Builds/Git auto-deployment disconnected for this Worker to avoid a second
   uncoordinated publisher. Review the first deployment's logs before relying
   on unattended deployment. Rotate API tokens before expiry.

CI builds exactly the canonical prefix (`VITE_API_BASE_URL=/lms/api`), retains only the tested
artifact from the current run, and installs pinned Wrangler without a production
token. The deploy job verifies the target Worker identity, active version,
runtime, bindings and protected API before staging a new version. Upload uses
no-bundle with additional module discovery disabled, existing variables/secrets
retained, and no routes, DNS, custom domains or public previews configured.
The existing version must remain active until the staged metadata and latest
main SHA are verified. After promotion, it checks the public `/lms/login`
HTML and actual entry asset bytes against the tested build and confirms the
unauthenticated API remains denied. A failed smoke restores the previous
verified version only if the candidate is still active; an unrelated
concurrent deployment is never intentionally overwritten.

To pause auto-deployment, unset `CLOUDFLARE_FRONTEND_AUTO_DEPLOY` before the next
main push. Cancel any pending deployment job separately and do not interrupt a
promotion in progress. Rotate/revoke its environment secret if necessary. A
production rollback remains a Worker **version** operation, not a route or
secret change. This is frontend/gateway delivery only; it does not change Render,
portal SSO settings or database migrations.

Native [Workers Builds](https://developers.cloudflare.com/workers/ci-cd/builds/configuration/)
can deploy from an existing Worker connected to Git, but normally publishes
on the selected branch's push rather than waiting on these independent CI jobs.
It may also require broader generated credentials. This gated approach keeps
the current Worker and existing CI as the release authority.
