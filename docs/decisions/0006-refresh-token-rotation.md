# 6. Refresh-token rotation in an httpOnly cookie, and account lockout

Status: accepted. Supersedes [ADR 0004](0004-session-storage-token.md).

## Context

A single bearer token kept in sessionStorage could not be revoked before expiry, was lost on reload
after expiry, and password guessing was limited only by a per-IP rate limit.

## Decision

- **Access token**: unchanged short-lived JWT sent as a Bearer header and kept in sessionStorage.
- **Refresh token**: opaque 256-bit random value. Only its SHA-256 hash is stored (`refresh_tokens`).
  It is delivered in the `sentinels_refresh` cookie with `HttpOnly`, `SameSite=Lax`,
  `Path=/api/v1/auth` and `Secure` in production, and is also returned in the JSON body for
  non-browser API clients. Lifetime: `REFRESH_TOKEN_EXPIRE_HOURS` (default 8).
- **Rotation**: every `POST /auth/refresh` revokes the presented token and issues a successor in the
  same token family.
- **Reuse detection**: presenting a token that was already rotated or revoked revokes every token in
  its family and writes `auth.refresh_reuse_detected` to the audit chain.
- **Logout**: `POST /auth/logout` revokes the current token; `{"all_sessions": true}` (requires a
  valid access token) revokes all of the user's tokens. The cookie is cleared in both cases.
- **Sessions**: `GET /auth/sessions` lists active sessions (id, timestamps, IP, user agent, never the
  token); `DELETE /auth/sessions/{id}` revokes one.
- **Lockout**: after `MAX_FAILED_LOGINS` (default 5) wrong passwords an account is locked for
  `ACCOUNT_LOCKOUT_MINUTES` (default 15). Login returns `423 Locked` with `Retry-After` while locked,
  and `auth.account_locked` is audit-logged. A successful login resets the counter.
- **CORS**: credentials are allowed for the explicitly configured origins only (wildcards are already
  rejected in production). The console sends `credentials: "include"` on API calls.
- **CSRF**: the refresh cookie is `SameSite=Lax` and scoped to `/api/v1/auth`, and cross-site form
  posts do not carry Lax cookies on POST, so refresh and logout cannot be triggered cross-site.
  Other endpoints authenticate with the Bearer header, which browsers never attach automatically.

## Consequences

- Sessions can be revoked server-side, and stolen refresh tokens are detected when replayed.
- The console refreshes silently on a 401 and shortly before the access token expires; it signs out
  through the API on explicit logout and idle timeout.
- Concurrent refreshes from several tabs with the same cookie can look like reuse; the console
  de-duplicates refreshes within a tab.
- Lockout can be abused to lock a known username; the lock is time-bound and audit-logged.
