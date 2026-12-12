# Security policy

Sentinels is a portfolio and research project, not a production banking system.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's "Report a vulnerability" (Security advisories) on this repository rather than opening a public issue. Include reproduction steps and the affected commit. You can expect an acknowledgement within 7 days.

## Scope

In scope: the API gateway (authentication, RBAC, prompt-injection defence, quarantine), the audit chain, the execution guardrails and the frontend. Bypasses of the injection detector are welcome; please include the payload so it can be added to the red-team dataset.

## Hardening notes for deployers

- Set a strong random SECRET_KEY and AUDIT_HMAC_KEY; the app refuses to start in production with the default key.
- Change all demo passwords (SEED_DEMO_PASSWORD) or do not run the seed command.
- The rate limiter is in-process; use a shared store (e.g. Redis) behind multiple replicas.
- Terminate TLS in front of both services.
