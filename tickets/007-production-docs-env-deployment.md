# Ticket 007 — Document production environment variables, deployment requirements, and startup commands

## Summary
Write complete production deployment documentation for the LMS under `/lms`: all environment variables (Django + Vite + nginx), infrastructure requirements, Docker Compose startup commands, and operational notes. This is the reference doc for deploying LMS alongside CRM at `app.vsph.in/lms`.

## Background
Currently `.env.example` (backend) and `frontend/.env.example` exist but are minimal and don't cover `/lms` prefixing, Gunicorn, NGINX, cookie paths, or production security settings. `frontend/README.md` covers frontend dev + a basic Docker build but not the full stack under `/lms`.

## Proposal Reference
- Section 6, Phase 1: "Configure the LMS frontend's base path, backend API prefix, authentication redirects, static assets, CORS/CSRF, cookies and deep links."
- Section 5: Cookie scope (secure, HTTP-only, SameSite, path), CSRF validation, callback URLs
- Section 6, Phase 3: Portal + gateway authorization deployment

## Files to Create / Touch
| File | Change |
|------|--------|
| `DEPLOYMENT.md` (new, repo root) | Full production deployment guide: prerequisites, env vars, docker compose commands, nginx reverse proxy example, health checks, rollback |
| `.env.example` (backend) | Add production vars: `SESSION_COOKIE_PATH`, `CSRF_COOKIE_PATH`, `CSRF_TRUSTED_ORIGINS`, `GUNICORN_WORKERS`, `SECURE_SSL_REDIRECT`, `ALLOWED_HOSTS` for `app.vsph.in` |
| `frontend/.env.example` | Add `VITE_API_BASE_URL=http://localhost/lms/api` example; document `VITE_` prefix requirement |
| `frontend/README.md` | Add `/lms` deployment section + production Docker build with `--build-arg VITE_API_BASE_URL` |
| `docker-compose.yml` | Add comments/docs for each env var used |

## Environment Variables to Document

### Backend (Django)
| Var | Example | Purpose |
|-----|---------|---------|
| `SECRET_KEY` | `...` | Django secret key (required, production) |
| `DEBUG` | `False` | Must be False in production |
| `ALLOWED_HOSTS` | `app.vsph.in,localhost` | Allowed host headers |
| `DB_NAME/USER/PASSWORD/HOST/PORT` | `lms_db/postgres/.../db/5432` | PostgreSQL connection |
| `REDIS_URL` | `redis://redis:6379/1` | Cache + Celery broker |
| `CELERY_BROKER_URL` | `redis://redis:6379/0` | Celery task broker |
| `FRONTEND_URL` | `https://app.vsph.in/lms` | CORS + email links origin |
| `BACKEND_PUBLIC_URL` | `https://app.vsph.in/lms/api` | Public backend URL |
| `SESSION_COOKIE_PATH` | `/lms/` | Session cookie path scope |
| `CSRF_COOKIE_PATH` | `/lms/` | CSRF cookie path scope |
| `CSRF_TRUSTED_ORIGINS` | `https://app.vsph.in` | CSRF trusted origins |
| `SECURE_PROXY_SSL_HEADER` | `HTTP_X_FORWARDED_PROTO,https` | Behind HTTPS proxy |
| `EMAIL_BACKEND` | `django.core.mail.backends.smtp.EmailBackend` | Production email |
| `DEFAULT_FROM_EMAIL` | `noreply@app.vsph.in` | Sender address |
| `USE_S3` | `True` | S3 media storage in production |
| `AWS_S3_*` | ... | S3 bucket credentials |

### Frontend (Vite)
| Var | Example | Purpose |
|-----|---------|---------|
| `VITE_API_BASE_URL` | `https://app.vsph.in/lms/api` | Backend API base (browser-reachable) |
| `VITE_CSRFTOKEN` | (optional) | Static CSRF override |

### Nginx / Proxy
| Var | Example | Purpose |
|-----|---------|---------|
| `NGINX_HOST` | `app.vsph.in` | Public hostname |
| `SSL_CERT/KEY` | ... | TLS certificates |
| `BACKEND_PORT` | `8000` | Backend container port |
| `FRONTEND_PORT` | `5173` | Frontend container port |

## Startup Commands
```bash
# Clone repo
git clone https://github.com/vsph-global/vsph-lms.git
cd vsph-lms

# Copy env files
cp .env.example .env
cp frontend/.env.example frontend/.env
# Edit .env with production values

# Build and start
docker compose up -d --build

# Check health
docker compose ps
docker compose logs --tail=50 backend frontend nginx

# Stop
docker compose down

# Run migrations (if needed outside compose)
docker compose exec backend python manage.py migrate --noinput

# Collect static (production)
docker compose exec backend python manage.py collectstatic --noinput
```

## Acceptance Criteria
- [ ] `DEPLOYMENT.md` exists at repo root with all sections above
- [ ] `.env.example` and `frontend/.env.example` include all new production vars with examples
- [ ] `docker-compose.yml` comments explain each env var
- [ ] `frontend/README.md` documents `/lms` deployment + production Docker build
- [ ] Docs reviewed by coworker (CRM owner) for consistency with CRM deployment docs

## Dependencies
- Tickets 001–006 must be complete (docs describe what was built)

## Estimate
Small-to-medium — documentation only, but must be accurate and complete.

---

**Branch:** `ticket/007-production-docs-env-deployment`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
