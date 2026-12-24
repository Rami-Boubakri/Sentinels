# Threat model

Assets: customer credit data, credit decisions (stage, provisioning, limits, restructuring), the audit trail, user credentials.
Trust boundaries: browser ↔ API, API ↔ LLM provider, LLM output ↔ execution layer, operators ↔ department workers.

## OWASP Top 10 for LLM Applications (2025)

| Risk | Control in Sentinels | Where |
|---|---|---|
| LLM01 Prompt injection | Multi-view normalisation + 50 signatures + obfuscation heuristics + optional classifier; blocked inputs quarantined (403); prompt isolation in `<event_data>`; sanitiser strips delimiters | `security/*`, `services/intake.py` |
| LLM02 Sensitive information disclosure | Agents receive only the customer fields they need; RBAC scopes reads per department; no secrets in prompts; no PII in logs | `agents/analysis`, `services/views.py` |
| LLM03 Supply chain | Locked deps (uv.lock, package-lock), pip-audit, npm audit, Dependabot, CodeQL | `.github/` |
| LLM04 Data and model poisoning | No fine-tuning or retrieval store; inputs are per-request only | n/a |
| LLM05 Improper output handling | Output parsed into Pydantic `AgentReport` (enums, ranges); invalid output → `analysis_failed`; nothing executes from raw text | `schemas/agent.py` |
| LLM06 Excessive agency | Agents only propose; execution needs human approval; actions restricted to the department mandate; numeric guardrails | `agents/execution/policies.py` |
| LLM07 System prompt leakage | Extraction signatures; system prompt contains no secrets | `security/patterns.py` |
| LLM08 Vector and embedding weaknesses | No RAG component | n/a |
| LLM09 Misinformation | Confidence floor 0.6 for execution; human review; failed analyses never execute | `services/reports.py` |
| LLM10 Unbounded consumption | Rate limits per IP/user/login; payload size limits; LLM timeouts and bounded retries | `security/rate_limit.py`, `agents/llm/groq.py` |

## MITRE ATLAS

| Technique | Mitigation |
|---|---|
| AML.T0051 LLM Prompt Injection (direct/indirect) | Detector, quarantine, prompt isolation, human approval |
| AML.T0054 LLM Jailbreak | Role-hijack and jailbreak signatures; output schema; guardrails independent of the model |
| AML.T0056 LLM Meta Prompt Extraction | Extraction signatures; no secrets in prompts |
| AML.T0053 LLM Plugin Compromise / tool misuse | Execution is deterministic code with allowlisted actions, not model-invoked tools |
| AML.T0029 Denial of ML Service | Rate limiting, input size caps, timeouts |
| AML.T0048 External Harms | Human-in-the-loop, audit chain for accountability |

## STRIDE

| Threat | Example | Control |
|---|---|---|
| Spoofing | Forged identity on approvals | argon2 hashes, signed JWT with iss/aud/exp/jti, login rate limit |
| Tampering | Editing audit rows or decisions | SHA-256 hash chain + optional HMAC, `/audit/verify`; conditional state transitions (409 on races) |
| Repudiation | "I never approved that" | Audit entries carry the real authenticated actor and role |
| Information disclosure | Worker reading another department | RBAC filtering on tickets, reports and SSE events |
| Denial of service | Flooding events | Sliding-window rate limits, size limits |
| Elevation of privilege | Worker approving outside mandate | Role + department checks on every transition; mandate check in executor |

## Residual risks

- Signature detection misses novel paraphrases (see `redteam-results.md`); human review is the backstop.
- Rate limiter is shared through Redis when configured; during a Redis outage it falls back to per-replica in-process counters.
- The access JWT in sessionStorage is readable by injected scripts; mitigated by a strict CSP, no third-party scripts and a short lifetime. The refresh token is in an httpOnly cookie, rotated on every use, with reuse detection.
