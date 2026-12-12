# API (v1)

Base: `/api/v1`. Interactive OpenAPI docs at `/docs`. All routes except `/auth/token` and `/health` require `Authorization: Bearer <jwt>`.

| Method | Path | Roles | Notes |
|---|---|---|---|
| POST | /auth/token | public | form: username, password → access token |
| GET | /auth/me | any | current principal |
| POST | /events | admin, operator | `{source, customer_id, event_type, details, metadata?}`; 403 + quarantine_id if blocked, 429 when rate limited |
| GET | /tickets | any (scoped) | paginated, filters: status, event_type, q |
| GET | /tickets/{id} | any (scoped) | ticket with reports and actions |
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
| GET | /security/quarantine | admin | |
| POST | /security/quarantine/{id}/release, /dismiss | admin | |
