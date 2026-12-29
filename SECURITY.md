# Security policy

Sentinels is a portfolio and research proof-of-concept, not a production core banking system.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's "Report a vulnerability" (Security advisories) on this repository rather than opening a public issue. Include reproduction steps and the affected commit. You can expect an acknowledgement within 7 days.

## Scope

In scope: the API gateway (authentication, RBAC, prompt-injection defence, quarantine), the audit chain, the execution guardrails and the frontend. Bypasses of the injection detector are welcome; please include the payload so it can be added to the red-team dataset.

## Hardening notes for deployers

- Run `scripts/prod-setup.ps1` (Windows) or `scripts/prod-setup.sh` (Linux/macOS) to generate strong CSPRNG `SECRET_KEY`, `AUDIT_HMAC_KEY`, and `POSTGRES_PASSWORD` values; the API refuses to start in `APP_ENV=production` with the development secret or wildcard CORS.
- Change all demo passwords (`SEED_DEMO_PASSWORD`) or disable demo seeding on any shared deployment.
- Sliding-window rate limiting uses Redis (`REDIS_URL`) when configured and falls back to an in-process store when unset.
- The backend runs a single uvicorn worker (`--workers 1`) because the SSE `EventBroker`, background analysis pool, and Groq free-tier throttle are in-process.
- Terminate TLS at a reverse proxy (Caddy, Nginx, Envoy, or cloud ALB) in front of both services for any non-localhost deployment.
