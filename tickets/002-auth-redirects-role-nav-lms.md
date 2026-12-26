# Ticket 002 — Fix authentication redirects, password reset, invite links, and role-based navigation under `/lms`

## Summary
Ensure every authentication flow (login, logout, forgot password, reset password, set password, invite accept, change password) and every role-based redirect works correctly when the LMS is served under the `/lms` base path. This includes the `from` location state so post-login deep links return the user to the correct `/lms/...` page.

## Background
Currently `ProtectedRoute.tsx` navigates to `/login` and role home paths without any prefix. Email-based flows (forgot-password, reset-password, invite accept, change-password, reinvite) return to hardcoded paths. The proposal requires that unauthenticated visitors to `/lms` be redirected to the central portal sign-in, and after sign-in return to an allowlisted path under `/lms`.

## Proposal Reference
- Section 5: "Unauthenticated visitor opens `/lms` → Redirect to central portal sign-in; return only to an allowlisted path after sign-in"
- Section 5: "Authorized LMS user opens `/lms` → Allow forwarding to LMS's existing login or authenticated application"
- Section 6, Phase 1: "Configure the LMS frontend's ... authentication redirects ... cookies and deep links."

## Files to Touch
| File | Change |
|------|--------|
| `frontend/src/features/auth/ProtectedRoute.tsx` | All `Navigate` targets prefixed with `/lms` (`/lms/login`, `/lms/<role>/home`) |
| `frontend/src/features/auth/pages/Login.tsx` | Post-login redirect target uses `/lms` + `from` state; role picker redirects to `/lms/<role>/home` |
| `frontend/src/features/auth/pages/ForgotPassword.tsx` | Post-submit redirect to `/lms/login` (with message) |
| `frontend/src/features/auth/pages/ResetPassword.tsx` | Post-reset redirect to `/lms/login` |
| `frontend/src/features/auth/pages/SetPassword.tsx` | Post-set-password redirect to `/lms/login` (invite onboarding) |
| `frontend/src/features/shared/ChangePassword.tsx` | Post-change redirect to current role's `/lms/<role>/home` |
| `frontend/src/lib/constants.ts` | Ensure `ROLE_PATHS` values match ticket 001 (`/lms/...`) |
| `frontend/src/hooks/useAuth.ts` (if exists) | Any redirect logic using hardcoded root paths |
| `accounts/views.py` (backend) | Password reset / invite email links must point to `FRONTEND_URL/lms/reset-password?token=...` etc. |

## Acceptance Criteria
- [ ] Unauthenticated user at `/lms/org-admin/...` → redirected to `/lms/login` with `state={{ from: '/lms/org-admin/...' }}`
- [ ] After login, user returned to the `from` path under `/lms/`
- [ ] Forgot password → email sent; reset link in email opens `/lms/reset-password?token=...`
- [ ] Reset password success → redirect to `/lms/login`
- [ ] Invite accept link → opens `/lms/set-password?token=...`; success → `/lms/login`
- [ ] Change password success → redirect to user's role home under `/lms/`
- [ ] Logout clears session and redirects to `/lms/login`
- [ ] Role picker on login redirects to `/lms/<role>/home`
- [ ] `npm run lint` passes; vitest suite still passes

## Dependencies
- Ticket 001 (base path must be established first)
- Ticket 003 (API namespacing affects auth endpoint URLs)

## Estimate
Medium — touches all auth pages + backend email link generation.

---

**Branch:** `ticket/002-auth-redirects-role-nav-lms`
**PR target:** `main`
**Reviewed by:** coworker (CRM owner)
