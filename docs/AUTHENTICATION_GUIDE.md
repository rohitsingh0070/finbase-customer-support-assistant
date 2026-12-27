# Authentication & Security Guide

FinBase implements cookie-based JWT authentication with revocable refresh sessions and CSRF protection.

## Security Model
- **Password hashing:** `bcrypt` (plain-text passwords are never stored).
- **Access tokens:** short-lived HS256 JWT (`ACCESS_TOKEN_EXPIRE_MINUTES=15`) stored in an **HttpOnly** cookie (`finbase_access_token`).
- **Refresh sessions:** opaque random tokens stored **SHA-256 hashed** in PostgreSQL `user_sessions` and delivered in an HttpOnly cookie (`finbase_refresh_token`, scoped to `/api/auth`). Rotated on every refresh and revoked on logout.
- **CSRF protection:** double-submit cookie (`finbase_csrf_token`) matched against the `X-CSRF-Token` request header on all cookie-authenticated mutating requests.
- **Frontend storage:** No JWTs, refresh tokens, or passwords are stored in `localStorage`.

## Required Environment Variables
```env
JWT_SECRET_KEY=<generate with: python -c "import secrets; print(secrets.token_urlsafe(48))">
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
COOKIE_SECURE=false        # set true in production HTTPS
COOKIE_SAMESITE=lax        # set none in cross-origin HTTPS production
CSRF_PROTECTION_ENABLED=true
```

## Endpoints
- `POST /api/auth/register` — create account (`user` role), issue cookies + CSRF token
- `POST /api/auth/login` — verify bcrypt hash, issue cookies + CSRF token
- `POST /api/auth/logout` — revoke refresh session & clear cookies (requires `X-CSRF-Token`)
- `GET /api/auth/me` — return current authenticated user profile
- `POST /api/auth/refresh` — rotate refresh session & issue new access token

## Promoting an Admin Account
New signups always receive `role='user'`. Promote an account directly in Neon SQL Editor:
```sql
UPDATE users SET role = 'admin' WHERE email = 'admin@yourdomain.com';
```
Then sign out and sign back in so the JWT carries the `admin` role claim.
