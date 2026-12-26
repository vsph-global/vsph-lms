# Ticket 003 — Namespace all LMS API endpoints under `/lms/api`

## Summary
Prefix every Django REST API route with `/lms/api/` so the LMS backend can be reverse-proxied at `app.vsph.in/lms/api/*` without colliding with CRM (`/crm/api/*`) or the portal (`/`).

## Background
Currently `lms_core/urls.py` mounts all API routes directly under `/api/`:
- `path("api/", include("accounts.urls"))` → `/api/auth/login/`, `/api/users/`, etc.
- `path("api/", include("rbac.urls"))`, `path("api/", include("curriculum.urls"))`, etc.
- `path("api/schema/")`, `path("api/docs/")`, `path("api/redoc/")`

The frontend `config.ts` builds URLs by concatenating `BASE_URL` + endpoint (e.g., `BASE_URL + '/auth/login/'`). With `VITE_API_BASE_URL=http://localhost:8010/api`, this produces `http://localhost:8010/api/auth/login/`.

Under `/lms`, all of these must become `/lms/api/auth/login/`, `/lms/api/users/`, etc.

## Proposal Reference
- Section 2.7: `/lms/*` = "LMS pages, assets and API endpoints under its own prefix"
- Section 6, Phase 1: "Configure the LMS frontend's ... backend API prefix ..."
- Section 6, Acceptance: "LMS loads at `/lms`, with no asset/API collisions or incorrect redirects."

## Files to Touch
| File | Change |
|------|--------|
| `lms_core/urls.py` | Wrap all `api/` routes under `path("lms/api/", include([...]))` so every endpoint becomes `/lms/api/...` |
| `frontend/src/config.ts` | `BASE_URL` should point to `/lms/api` (or `VITE_API_BASE_URL` includes `/lms/api`); endpoints remain relative and are concatenated correctly |
| `frontend/.env.example` | Example `VITE_API_BASE_URL=http://localhost:8010/lms/api` |
| `docker-compose.yml` | `VITE_API_BASE_URL` for frontend service: `http://localhost:${BACKEND_PORT:-8010}/lms/api` |
| `lms_core/settings.py` | `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS` may need `/lms` path considerations (cookies scoped by path) |
| `frontend/src/features/auth/` pages | Any hardcoded `/api/` strings must use `config.api` endpoints |

## Acceptance Criteria
- [ ] `GET /lms/api/schema/` returns the OpenAPI schema
- [ ] `POST /lms/api/auth/login/` authenticates and returns tokens
- [ ] `GET /lms/api/users/` lists users (authenticated)
- [ ] All other API endpoints (organizations, curriculum, rbac, analytics, gamification) respond under `/lms/api/`
- [ ] `/api/auth/login/` (old path) returns 404 (no collision with CRM)
- [ ] Frontend `config.ts` endpoints concatenate with `BASE_URL` to produce correct `/lms/api/...` URLs
- [ ] `npm run build` passes; vitest suite passes
- [ ] Django `python manage.py check` passes

## Dependencies
- Ticket 001 (frontend base path) — frontend must be built to consume `/lms/api`
- Ticket 002 (auth redirects) — login calls the namespaced API

## Estimate
Medium — URLconf restructure + frontend config + env vars across compose files.

---

**Branch:** `ticket/003-namespace-api-under-lms-api`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
