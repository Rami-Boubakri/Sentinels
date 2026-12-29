# Sentinels v1.0.0

First public release of **Sentinels** — a multi-agent NPL (non-performing loan) early-warning and credit-risk decision-support platform designed for the Tunisian banking context (BCT Circular 91-24 / 2023-02 and IFRS 9).

## Highlights

- **Multi-agent credit-risk orchestration:** 7 specialised department agents (`Risque`, `GGEI`, `Données Analytiques`, `Sfax`, `ALM`, `Garanties`, `Recouvrement`) routed by deterministic rules, reviewed by humans (approve, reject & re-analyse, modify, and **Re-run analysis** recovery), and executed behind deterministic policy guardrails.
- **Hardened AI security gateway:** 3-layer prompt-injection defence (Unicode normalisation, multilingual EN/FR/AR/Darija signatures, and heuristic scoring) with pre-LLM quarantine (HTTP 403), an interactive **Payload Lab**, and zero false positives on the red-team corpus.
- **Production-ready Groq AI + offline mock:** runs fully offline with a deterministic mock provider or live on **Groq (`qwen/qwen3.8-27b`)** with a process-wide client-side concurrency/RPM/TPM throttle and shared 429 cooldown tuned for the free tier.
- **Tamper-evident governance & compliance:** append-only SHA-256 hash-chained audit trail with optional HMAC-SHA256 signing (`AUDIT_HMAC_KEY`), verifiable via `/api/v1/audit/verify`, plus JSON/CSV audit exports and printable HTML ticket dossiers with SHA-256 fingerprints.
- **Realistic synthetic Tunisian banking datasets:** deterministic `demo` (7 fixtures), `large` (+500 `SYN-*` accounts, 180 tickets, 15 quarantined attacks), and `stress` (+5,000 accounts, 1,000 tickets) profiles with BCT class ↔ DPD ↔ IFRS 9 stage consistency.
- **Production deployment mode:** `docker-compose.prod.yml` (non-root, read-only root filesystems, resource limits, JSON logs, strict rate limits) and one-command setup scripts (`scripts/prod-setup.ps1`, `scripts/prod-up.ps1`, `scripts/prod-setup.sh`).

## Container Images & SBOMs

- `ghcr.io/rami-boubakri/sentinels-backend:1.0.0`
- `ghcr.io/rami-boubakri/sentinels-frontend:1.0.0`
- SPDX JSON SBOMs attached to this release, with SLSA build provenance attestations pushed to GHCR.

## Getting Started

- **Offline quick start:** `cp .env.example .env && docker compose up --build`
- **Production mode with Groq AI:** see [docs/walkthrough.md](docs/walkthrough.md)
