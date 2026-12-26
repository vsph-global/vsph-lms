# Ticket 001 — Make LMS frontend routes work under `/lms` base path

## Summary
Convert the React/Vite frontend from root-path deployment (`/`) to a `/lms` base path so it can be hosted alongside CRM at `app.vsph.in/lms/*` per the VSPH Unified Application Portal proposal (Phase 1).

## Background
The proposal (Section 6, Phase 1) requires deploying LMS under `/lms` and `/lms/*` without disturbing CRM. Currently the frontend is hardcoded to root paths:
- `App.tsx` defines routes like `/login`, `/super-admin`, `/org-admin`, `/trainer`, `/student`, `/`
- `vite.config.ts` serves from root with no `base` option
- `ProtectedRoute.tsx` redirects to `/login`, `/super-admin/home`, etc.
- `constants.ts` `ROLE_PATHS` maps roles to `/super-admin`, `/org-admin`, `/trainer`, `/student`

## Proposal Reference
- Section 2.7: Route map — `/lms` = LMS entry point, `/lms/*` = LMS pages/assets/API
- Section 6, Phase 1: "Configure the LMS frontend's base path, backend API prefix, authentication redirects, static assets, CORS/CSRF, cookies and deep links."
- Section 6, Acceptance: "LMS loads at `/lms`, with no asset/API collisions or incorrect redirects."

## Files to Touch
| File | Change |
|------|--------|
| `frontend/vite.config.ts` | Add `base: '/lms/'` to `defineConfig` so Vite builds assets under `/lms/` |
| `frontend/src/App.tsx` | Wrap all routes under `/lms` prefix: `/lms/login`, `/lms/super-admin`, `/lms/org-admin`, `/lms/trainer`, `/lms/student`, `/lms/` |
| `frontend/src/features/auth/ProtectedRoute.tsx` | Update `Navigate` targets to `/lms/login`, `/lms/<role>/home`, etc. |
| `frontend/src/lib/constants.ts` | Update `ROLE_PATHS` to `/lms/super-admin`, `/lms/org-admin`, `/lms/trainer`, `/lms/student` |
| `frontend/nginx.conf` | Update `location /` to `location /lms/` (or handle prefix in the reverse proxy ticket) |
| `frontend/.env.example` | Document `VITE_API_BASE_URL` should include `/lms/api` when proxied |

## Acceptance Criteria
- [ ] `npm run build` produces assets referenced from `/lms/assets/...` (not `/assets/...`)
- [ ] `http://localhost:5173/lms/login` renders the login page
- [ ] `http://localhost:5173/lms/org-admin/home` renders the institute admin dashboard
- [ ] `http://localhost:5173/lms/trainer/home`, `/lms/student/home`, `/lms/super-admin/home` all render
- [ ] Protected routes redirect unauthenticated users to `/lms/login` (with `from` state preserved)
- [ ] Role-based navigation (sidebar links) all point under `/lms/...`
- [ ] `npm run lint` passes with zero errors
- [ ] Existing vitest suite still passes (968 passed / 1 skipped baseline)

## Dependencies
- None (first ticket). Ticket 003 (API namespacing) builds on this.

## Estimate
Small — config + route prefix changes, no new dependencies.

---

**Branch:** `ticket/001-frontend-base-path-lms`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
