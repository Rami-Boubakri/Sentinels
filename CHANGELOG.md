# Changelog

All notable changes to Sentinels are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- **License:** switched from MIT to PolyForm Noncommercial 1.0.0 for future releases; README rewritten. v1.0.0 and earlier versions remain under the MIT License.

## [1.0.0] - 2026-12-29

First public release of **Sentinels** — a multi-agent NPL (non-performing loan) early-warning and credit-risk decision-support platform built for the Tunisian banking context (BCT Circular 91-24 / 2023-02 and IFRS 9).

### Added
- **Multi-agent credit-risk orchestration:** 7 specialised department analysis agents (`DIR_RISQUE`, `DIR_GGEI`, `DIR_DATA`, `DIR_SFAX`, `DIR_ALM`, `DIR_GARANTIES`, `DIR_RECOUVREMENT`) routed by deterministic rules (`routing_matrix.py`), human review (approve, reject with re-analysis, modify, and **Re-run analysis** recovery for failed reports), and policy-guarded execution agents.
- **LLM providers & free-tier Groq throttle:** deterministic offline mock provider (`mock`) for reproducible offline demos, plus a hardened Groq provider (`qwen/qwen3.8-27b`) with process-wide concurrency capping, dual RPM/TPM token buckets, shared 429 cooldown, `Retry-After` handling, exponential backoff with jitter, and fail-fast 4xx handling.
- **Customer 360 & portfolio analytics:** `/customers` and `/customers/[id]` with BCT classification, IFRS 9 stage, collateral coverage, DPD, exposure trends, and full ticket/report/action history.
- **Compliance exports:** tamper-evident JSON/CSV audit exports and printable HTML ticket dossiers carrying SHA-256 fingerprints.
- **Admin RBAC & SLA tracking:** user management console (`/admin/users`) for create, lock/unlock, disable, password reset, and role/department updates; per-ticket SLA badges (`on_track`, `at_risk`, `breached`, `met`) and unified/department dashboards with live SSE updates.
- **Deterministic synthetic Tunisian banking datasets (`sentinels.seeds.synthetic`):** `demo` (7 fixtures), `large` (+500 `SYN-*` corporate accounts, 180 tickets, 15 quarantined events), and `stress` (+5,000 accounts, 1,000 tickets, 40 quarantined events), enforcing BCT class ↔ DPD ↔ IFRS 9 stage ↔ provisioning consistency and a valid audit hash chain (`docs/test-data.md`).
- **Scale & query performance (`0004_scale_indexes`):** SQL-aggregated portfolio and SLA summaries, `selectinload(Ticket.reports)` eliminating N+1 queries, and composite indexes on `customers`, `tickets`, and `reports`.
- **Production deployment mode:** `docker-compose.prod.yml` (non-root, read-only root filesystems, resource limits, JSON logs, HMAC-signed audit chain, strict rate limits), plus `scripts/prod-setup.ps1`, `scripts/prod-up.ps1`, and `scripts/prod-setup.sh` with CSPRNG secret generation and atomic file writes.
- **UI provider visibility:** header and report-card badges displaying the active AI provider and model (`Groq · qwen/qwen3.8-27b` vs `Mock (offline)`), plus `/health` reporting single-source version `1.0.0`, `llm_provider`, and `llm_model`.
- **Documentation & release automation:** step-by-step production walkthrough (`docs/walkthrough.md`), release checklist (`docs/release-checklist.md`), Architecture Decision Records (`docs/decisions/0001–0009`), and GHCR + SPDX SBOM + provenance release workflow (`.github/workflows/release.yml`).

### Security
- **Three-layer prompt-injection defence:** Unicode/encoding normalisation (Layer 1), multilingual EN/FR/AR/Darija regex signatures (Layer 2), and heuristic scoring (Layer 3), quarantining attacks pre-LLM with HTTP 403 and an interactive **Payload Lab** (`/security`). Evaluated against a red-team corpus (zero false positives).
- **Tamper-evident audit chain:** append-only SHA-256 hash-chained `audit_logs` with optional HMAC-SHA256 signing (`AUDIT_HMAC_KEY`) and verification endpoint (`GET /api/v1/audit/verify`).
- **Authentication & session hardening:** Argon2id password hashing, JWT access tokens, rotating `HttpOnly; Secure; SameSite=Lax` refresh cookies, session listing / logout-all, account lockout after failed logins, and Redis-backed sliding-window rate limiting.
- **Deterministic execution guardrails:** blocks out-of-policy approvals before execution (e.g. stage downgrades without credit committee, moratoriums > 12 months, low-confidence actions).

### Fixed
- **Report outcome presentation:** report cards list only the action parameters that belong to the report's action type; new reports are stored without unrelated parameters, and existing rows are cleaned when read. Guardrail blocks show the title `Blocked by guardrails` (including outcomes stored by earlier builds as `Blocked by execution guardrails`) with the violations below, and are attributed as `Requested by <user>`; executed actions keep `Approved by <user>`. The printable dossier and Customer 360 use the same wording.
- **Audit event labels:** every audit event type, including namespaced ones such as `auth.logout`, is shown with a consistent sentence-case label in the audit trail and the printable dossier.

### Changed
- **CI & security workflows:** PR concurrency cancellation, path-filtered jobs with an always-run `ci-ok` aggregate check, per-job timeouts, and `uv` / Next.js / Playwright / Docker BuildKit caching.

### Fixed
- **Blank `SECRET_KEY` handling:** empty or whitespace-only `SECRET_KEY=` falls back to the development key outside production while production strictly requires a random key ≥ 32 characters and forbids wildcard CORS.
- **Hermetic test isolation:** pytest suite ignores local `.env` and shell rate-limit/LLM overrides so tests pass reliably in any environment.
