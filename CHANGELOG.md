# Changelog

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
