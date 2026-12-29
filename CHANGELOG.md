# Changelog

## [1.2.0] - 2026-12-29

### Added
- **Deterministic synthetic test data profiles (`sentinels.seeds.synthetic`):** `demo` (7 fixed fixtures, default), `large` (+500 synthetic `SYN-*` Tunisian banking customers, 180 tickets across all 7 departments, 15 quarantined events), and `stress` (+5,000 synthetic customers, 1,000 tickets, 40 quarantined events). Supports `--profile` / `--seed` CLI flags and `SEED_PROFILE` / `SEED_RANDOM_SEED` in `.env` and Docker Compose. Enforces BCT Circular 91-24 / 2023-02 ↔ DPD ↔ IFRS 9 stage consistency, log-normal TND exposures, deliberate edge cases, and a valid SHA-256/HMAC audit hash chain. Documented in `docs/test-data.md`.
- **Scale & query performance (`0004_scale_indexes`):** SQL-aggregated portfolio summaries in `GET /api/v1/customers`, per-page ticket-count scoping, `selectinload(Ticket.reports)` on `GET /api/v1/tickets` (eliminating N+1 queries), single-query SQL SLA & department aggregations on `GET /api/v1/dashboards/unified`, and database indexes on `customers`, `tickets`, and `reports`.

### Changed
- **CI & security workflow optimization:** added `concurrency` cancellation for PRs, `dorny/paths-filter` path gating with an always-run `ci-ok` aggregate check, per-job `timeout-minutes`, `uv` / Next.js / Playwright Chromium / Docker BuildKit GHA caching, and fail-fast ordering so `e2e` and `docker` only run after `backend` and `frontend` pass.
- **Groq LLM provider:** updated default `GROQ_MODEL` to `qwen/qwen3.8-27b`, respected `Retry-After` headers on HTTP 429/503, and failed fast on non-retryable 4xx errors without leaking credentials.

### Fixed
- **Blank `SECRET_KEY` login 500:** an empty or whitespace-only `SECRET_KEY=` (as shipped in `.env.example`) now falls back to the development default outside production; production still rejects the default or keys under 32 characters, and the CI Docker job copies `.env.example` to `.env`.
- **Test suite isolation:** added `SENTINELS_ENV_FILE` override in `Settings` and disabled dotenv loading in `backend/tests/conftest.py`, preventing a developer's local `.env` (such as relaxed rate limits) from breaking rate-limit tests.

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
