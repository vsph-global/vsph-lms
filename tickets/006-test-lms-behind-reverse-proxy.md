# Ticket 006 — Test complete LMS behind a local reverse proxy

## Summary
End-to-end test the full LMS stack (frontend + backend + nginx reverse proxy) running locally under `/lms`, simulating the production `app.vsph.in/lms` deployment. Verify all user journeys, auth flows, API calls, static assets, media, deep links, refresh behavior, and logout.

## Background
Tickets 001–005 implement the `/lms` deployment. This ticket verifies everything works together behind NGINX, which is the production gateway pattern described in the proposal (Section 2: "Requests are proxied so that users remain on `app.vsph.in`").

## Proposal Reference
- Section 5: Authorization checks for "direct URL navigation, refresh, API calls and logout"
- Section 5: "Direct URL → 403 for unauthorized; never rely on frontend/menu visibility"
- Section 6, Phase 1: "Verify refreshes and direct URLs, login/logout, authorization, and compatibility on mobile and desktop."
- Section 6, Acceptance checklist items 120–126

## Files to Touch
| File | Change |
|------|--------|
| `tickets/006-test-lms-behind-reverse-proxy.md` | This ticket (test plan, no code changes) |
| `docker-compose.yml` | May need a local test profile or port mapping for `localhost:80` → nginx |
| `tests/` (new) | Optional: a local test script (`scripts/test-lms-proxy.sh` or Python) that curls key endpoints |

## Test Plan (execute manually)
### 1. Stack comes up
- [ ] `docker compose up -d --build` — all 5 containers healthy
- [ ] `docker compose ps` shows backend (gunicorn), frontend (nginx), reverse-proxy nginx, db, redis

### 2. Frontend loads under `/lms`
- [ ] `GET http://localhost/lms/` → `200`, HTML shell with `/lms/assets/...` references
- [ ] `GET http://localhost/lms/login` → renders Login page
- [ ] `GET http://localhost/lms/org-admin/home` → redirects to `/lms/login` (unauthenticated)
- [ ] Deep refresh: `GET http://localhost/lms/org-admin/batches` after login → `200` (SPA fallback)

### 3. Authentication flows
- [ ] Login with `student@acme.edu` / `StudentPassword123` → redirects to `/lms/student/home`
- [ ] Login with `trainer@acme.edu` → `/lms/trainer/home`
- [ ] Login with `admin@acme.edu` → `/lms/super-admin/home`
- [ ] Forgot password → email sent (console backend); reset link opens `/lms/reset-password?token=...`
- [ ] Reset password → success → `/lms/login`
- [ ] Invite accept → `/lms/set-password?token=...` → success → `/lms/login`
- [ ] Change password → success → role's `/lms/<role>/home`
- [ ] Logout → clears localStorage, redirects to `/lms/login`

### 4. API namespacing
- [ ] `GET http://localhost/lms/api/schema/` → `200` OpenAPI JSON
- [ ] `POST http://localhost/lms/api/auth/login/` → `200` tokens
- [ ] `GET http://localhost/lms/api/users/` → `200` (authenticated) / `401` (unauthenticated)
- [ ] `GET http://localhost/api/auth/login/` → `404` (old path must not collide with CRM)

### 5. Static assets & media
- [ ] `GET http://localhost/lms/assets/index-*.js` → `200`, cached (`Cache-Control: immutable`)
- [ ] `GET http://localhost/lms/static/...` → `200` (collected static)
- [ ] Media file uploaded by authenticated user → accessible at `/lms/media/...`
- [ ] Media file requested unauthenticated → `401`/`403`

### 6. Role-based navigation
- [ ] Student sidebar links all under `/lms/student/...`
- [ ] Trainer sidebar links all under `/lms/trainer/...`
- [ ] Institute Admin sidebar links all under `/lms/org-admin/...`
- [ ] Super Admin sidebar links all under `/lms/super-admin/...`
- [ ] Cross-role access denied (student hits `/lms/org-admin/...` → `403`/redirect)

### 7. Direct URL protection (simulated)
- [ ] Unauthenticated `GET http://localhost/lms/` → redirect to login (not CRM portal)
- [ ] Direct `GET http://localhost/lms/api/...` without token → `401`

### 8. Teardown
- [ ] `docker compose down` stops all containers cleanly
- [ ] Volumes (`postgres_data`, `redis_data`, `media_data`) persist or are removable as desired

## Acceptance Criteria
- [ ] All 8 test areas above pass
- [ ] No console errors in frontend (404s on assets/API)
- [ ] Backend logs show no 500 errors during the test flow
- [ ] Results documented in `tests/lms-proxy-test-results.md` (pass/fail per area)

## Dependencies
- Tickets 001–005 must be complete and merged

## Estimate
Medium — manual testing + documentation; no feature code.

---

**Branch:** `ticket/006-test-lms-behind-reverse-proxy`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
