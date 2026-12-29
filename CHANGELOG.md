# Changelog

## [1.1.1] - 2026-12-29

### Fixed
- Login (`POST /api/v1/auth/token`) returned 500 when the Docker stack was started from a `.env` copied from `.env.example`, because the empty `SECRET_KEY=` was used as the JWT signing key. A blank or whitespace-only `SECRET_KEY` now falls back to the development default outside production, production still refuses the default or short keys, and the API logs a warning while the development default is in use.
- The CI Docker smoke job now copies `.env.example` to `.env` before `docker compose up`, so it exercises the same configuration as the README quick start.

## [1.1.0] - 2026-12-24

### Added
- **Distributed rate limiting & auth hardening:** Redis-backed atomic sliding-window rate limiter with automatic in-process fallback (`redis:7-alpine` in Docker Compose), `httpOnly` refresh-token rotation with reuse-detection family revocation, server-side logout and active-session management (`/api/v1/auth/sessions`), and 5-attempt / 15-minute account lockout (`423 Locked`).
- **Three-layer AI security engine & Payload Lab:** expanded Layer 1 de-obfuscation (homoglyphs, zero-width/bidi, Base64/URL-safe Base64 with Arabic support, hex, ROT13, leetspeak), 86 multilingual signatures (English, French, Arabic script, Tunisian Darija), deterministic Layer 3 heuristic anomaly scorer, 149-sample baseline/holdout red-team benchmark gated in CI (`--check`), and the live **Payload Lab** tab on `/security` (`POST /api/v1/security/analyze-payload`, `GET /api/v1/security/engine-info`).
- **Customer 360 & verifiable compliance exports:** `/customers` and `/customers/[id]` risk profiles with IFRS 9 stage/region/segment exposure charts, collateral coverage and derived DPD; verifiable audit exports (`GET /api/v1/audit/export` in JSON with `bundle_sha256` and formula-injection-safe CSV) and ticket compliance dossiers (`GET /api/v1/tickets/{id}/export` in JSON with `dossier_sha256` and CSP-hardened printable HTML).
- **Admin user management & SLA tracking:** admin-only `/admin/users` CRUD, role edits, enable/disable, unlock and password reset (with session revocation and self-demotion guard), plus ticket SLA due dates (`0003_ticket_sla`), status badges (`on_track`, `at_risk`, `breached`, `met`), dashboard SLA summary, and `/tickets?sla=` filtering.
- **Testing & repo hygiene:** concurrent load benchmark (`backend/scripts/load_test.py`), OpenAPI contract fuzzing fixes (NUL-byte URL 422, 32-bit ID bounds, shared error schemas), parallel Playwright E2E execution, and ADRs 0005–0009.

### Fixed
- Eliminated unauthenticated `/auth/refresh` 401 console errors on `/login` and `/dashboard`, bringing Lighthouse Best Practices to 100 across all audited pages.
- Cleaned up `urllib` static-analysis warnings in `scripts/demo_scenarios.py` and `scripts/docker_smoke.py`.

## [1.0.0] - 2026-12-12

### Added
- Enterprise backend layout (backend/src/sentinels) with FastAPI, SQLAlchemy 2, PostgreSQL and Alembic migrations.
- Authentication (argon2 + JWT), role-based access control and per-department data scoping.
- Layered prompt-injection defence (normalisation, 50 signatures, obfuscation heuristics, optional classifier), quarantine workflow and red-team evaluation.
- Hash-chained, optionally HMAC-signed audit log with /api/v1/audit/verify.
- Report state machine with human approval, rejection/re-analysis and edits.
- Execution agents with deterministic policy guardrails.
- Full routing matrix across 7 departments including Recouvrement; parallel agent execution.
- Deterministic mock LLM provider for offline demos; Groq provider with schema-validated output.
- Role-aware Next.js console with login, dashboards, review workflow, audit and security pages; light/dark themes.
- Docker Compose stack, CI and security workflows, Dependabot, docs (architecture, threat model, API, ADRs).

### Fixed
- Broken run instructions, deprecated FastAPI/SQLAlchemy APIs, frontend build and lint errors, stray files and BOMs.
