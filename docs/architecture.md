# Architecture

```
Browser (Next.js console, access JWT in sessionStorage, refresh token in httpOnly cookie)
   │  HTTPS, Bearer token, authenticated SSE (fetch stream)
   ▼
FastAPI gateway (backend/src/sentinels)
   ├─ request-id + JSON logging, security headers, CORS allowlist
   ├─ auth: argon2 password hashes, PyJWT (iss/aud/exp/jti), RBAC (admin, operator, department_worker, auditor)
   ├─ intake: rate limits → schema validation → injection scan → quarantine | sanitise → ticket
   ▼
Orchestrator (routing matrix, 12 event types, staged + parallel)
   ├─ analysis agents (one per department, LLM via provider: mock | groq)
   │     prompt isolation in <event_data>, Pydantic-validated JSON output, failures flagged
   ▼
Report state machine (pending_review → validated → executed | blocked; reject → reanalyzing)
   ▼  human approval (department worker or admin)
Execution agents + deterministic policy guardrails → customer record changes
   ▼
Hash-chained audit log (SHA-256, optional HMAC) — /api/v1/audit/verify
PostgreSQL (Alembic migrations)
```

## Layers

| Package | Responsibility |
|---|---|
| `api/v1` | HTTP routes only; delegates to services |
| `core` | auth, passwords, tokens, dependencies, audit chain, SSE broker |
| `security` | normalisation, signatures, injection detector, sanitiser, validation, rate limiting |
| `orchestrator` | routing matrix and pipeline (parallel per stage, later stages receive earlier findings) |
| `agents/analysis` | department profiles, prompt construction, output parsing |
| `agents/llm` | provider interface, Groq HTTP client, deterministic mock |
| `agents/execution` | per-action policies and executor |
| `services` | report state machine, intake, RBAC read models |
| `models` / `schemas` | SQLAlchemy tables / Pydantic contracts |

## Routing

Events are routed by type to staged department sets. Agents within a stage run in parallel; the next stage receives the previous findings as context. The regional agent (Sfax) runs only when the customer is in that region.

## Departments

Risque, GGEI (large accounts), Data, Sfax regional, ALM, Garanties, Recouvrement.
