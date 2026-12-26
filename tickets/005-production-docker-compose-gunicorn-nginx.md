# Ticket 005 — Production-ready Docker Compose using Gunicorn and NGINX

## Summary
Replace the development-only Docker Compose setup (`runserver` backend, Vite dev server frontend) with a production-grade stack: Gunicorn + NGINX for the backend, NGINX serving the built frontend, and a reverse proxy that routes `/lms/*` to the LMS backend/frontend while keeping CRM at `/crm/*` and the portal at `/`.

## Background
Current `docker-compose.yml`:
- Backend: `python manage.py runserver 0.0.0.0:8000` (development server, not production-safe)
- Frontend: Vite dev server (`vite --host`) with hot reload
- No NGINX reverse proxy; no Gunicorn; no SSL termination; no security headers at the edge

The proposal (Section 6, Phase 1) requires a production-ready deployment with proper static/media serving, CORS/CSRF behind a proxy, and origin protection.

## Proposal Reference
- Section 5: "Deny-by-default rules... origin protection and server-side token/session validation"
- Section 5: "Scope session cookies where appropriate (distinct names, secure, HTTP-only, SameSite and path settings)"
- Section 6, Phase 1: "Production Docker Compose configuration using Gunicorn and NGINX"

## Files to Touch
| File | Change |
|------|--------|
| `Dockerfile` | Add Gunicorn (`pip install gunicorn` or already in requirements); multi-stage build; `CMD ["gunicorn", ...]` instead of `runserver` |
| `frontend/Dockerfile` | Multi-stage: build stage (npm ci + vite build), production stage (nginx serving `dist/`) |
| `docker-compose.yml` | Add `nginx` reverse proxy service routing `/lms/*` → backend/frontend; backend uses Gunicorn; frontend uses production nginx image; env vars for `VITE_API_BASE_URL=http://localhost/lms/api` |
| `frontend/nginx.conf` | Update for `/lms/` base path: `location /lms/`, `location /lms/api/` proxy to backend, `location /lms/assets/` immutable cache |
| `nginx.conf` (root, new) | Reverse proxy config: `/lms` → LMS, `/crm` → CRM (placeholder), `/` → portal (placeholder), security headers, rate limiting |
| `.env.example` | Add production env vars: `GUNICORN_WORKERS`, `NGINX_HOST`, `SSL_*`, `SESSION_COOKIE_PATH=/lms/`, `CSRF_COOKIE_PATH=/lms/` |
| `lms_core/settings.py` | `SESSION_COOKIE_PATH`, `CSRF_COOKIE_PATH`, `CSRF_TRUSTED_ORIGINS`, `SECURE_PROXY_SSL_HEADER`, `USE_X_FORWARDED_HOST` |

## Acceptance Criteria
- [ ] `docker compose up -d --build` starts all services (db, redis, backend gunicorn, frontend nginx, reverse proxy nginx)
- [ ] Backend served by Gunicorn (not `runserver`) — `ps` shows `gunicorn` master/worker processes
- [ ] `http://localhost/lms/` serves the frontend SPA (nginx)
- [ ] `http://localhost/lms/api/auth/login/` proxies to the Gunicorn backend
- [ ] `http://localhost/lms/static/` and `http://localhost/lms/media/` served correctly
- [ ] Security headers present: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`
- [ ] `SESSION_COOKIE_PATH=/lms/` and `CSRF_COOKIE_PATH=/lms/` set in Django
- [ ] `docker compose down` cleanly stops all containers

## Dependencies
- Tickets 001–004 (base path, API namespacing, static/media must be working before wrapping in production compose)
- Ticket 006 (testing behind reverse proxy validates this ticket)

## Estimate
Large — new Dockerfiles, compose restructure, nginx config, settings for production cookies/headers.

---

**Branch:** `ticket/005-production-docker-compose-gunicorn-nginx`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
