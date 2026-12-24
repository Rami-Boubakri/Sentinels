# API (v1)

Base: `/api/v1`. Interactive OpenAPI docs at `/docs`. All routes except `/auth/login`, `/auth/token`, `/auth/refresh`, `/auth/logout` and `/health` require `Authorization: Bearer <jwt>`.

| Method | Path | Roles | Notes |
|---|---|---|---|
| POST | /auth/login | public | JSON `{username, password}` or form → access token + refresh token; sets `sentinels_refresh` httpOnly cookie. 401 bad credentials, 423 account locked (with `Retry-After`), 429 rate limited |
| POST | /auth/token | public | OAuth2 form login (same behaviour as `/auth/login`) |
| POST | /auth/refresh | refresh cookie or JSON `{refresh_token}` | rotates the refresh token and returns a new access token; replaying a rotated token revokes the token family (401) |
| POST | /auth/logout | refresh cookie and/or bearer | revokes the current refresh token; JSON `{"all_sessions": true}` with bearer revokes all sessions; clears the cookie |
| GET | /auth/sessions | any | active sessions of the caller (no tokens) |
| DELETE | /auth/sessions/{id} | any (own sessions) | revoke one session; 204 |
| GET | /auth/me | any | current principal |
| POST | /events | admin, operator | `{source, customer_id, event_type, details, metadata?}`; 403 + quarantine_id if blocked, 429 when rate limited |
| GET | /tickets | any (scoped) | paginated, filters: status, event_type, q |
| GET | /tickets/{id} | any (scoped) | ticket with reports and actions |
| GET | /tickets/{id}/export?format=json\|html | any (scoped) | compliance dossier: ticket, customer snapshot, visible department reports, execution actions, related audit entries, chain verification and `dossier_sha256`. `html` is a self-contained printable dossier (all values escaped, CSP `default-src 'none'; style-src 'unsafe-inline'`). 404 if not visible. Logged as `ticket.exported` |
| GET | /customers | any | paginated (`page`, `page_size`); filters `search` (name or customer ID), `segment`, `region`, `stage` or `ifrs9_stage`, `min_exposure`. Rows include `open_ticket_count`, `total_ticket_count`, `collateral_coverage_pct`, derived `days_past_due`; plus `summary` totals and available `filters` |
| GET | /customers/analytics/summary | any | portfolio totals and groups by IFRS 9 stage, segment and region (count, exposure, collateral, coverage, average DPD, open tickets) |
| GET | /customers/{customer_id} | any | Customer 360 dossier: profile, coverage ratio, linked tickets, department reports and executed/blocked actions visible to the caller; 404 if unknown |
| GET | /reports | any (scoped) | |
| POST | /reports/{id}/approve | admin, department_worker (own dept) | runs execution agent |
| POST | /reports/{id}/reject | admin, department_worker | `{reason}` → re-analysis |
| POST | /reports/{id}/retry | admin, department_worker | for analysis_failed |
| PATCH | /reports/{id} | admin, department_worker | human edit |
| GET | /dashboards/unified | admin, operator, auditor | |
| GET | /dashboards/department/{id} | admin, auditor, own worker | |
| GET | /stream | any | SSE, events filtered per subscriber |
| GET | /audit | admin, auditor | paginated |
| GET | /audit/verify | admin, auditor | chain + HMAC verification |
| GET | /audit/export?format=json\|csv | admin, auditor | optional `ticket_id`, `action` (event type) and `limit` (max 10,000). `json`: verifiable bundle with `exported_at`, `exported_by`, `chain_verification`, `entry_count`, `bundle_sha256`, `entries`. `csv`: UTF-8 CSV with formula-injection neutralisation. Both sent as attachments. Logged as `audit.exported` |
| GET | /security/quarantine | admin | |
| POST | /security/quarantine/{id}/release, /dismiss | admin | |
| POST | /security/analyze-payload | admin, auditor, operator | Dry run of the three-layer defence. Body `{payload, metadata?}`; returns verdict, risk score, thresholds, latency, per-layer breakdown, matched rules and decoded artifacts. Nothing is stored. 60 requests/min per user (`RATE_LIMIT_PAYLOAD_LAB_PER_MINUTE`). |
| GET | /security/engine-info | admin, auditor, operator | Engine version, layers, signature count, thresholds, de-obfuscators and baseline/holdout benchmark summary |
