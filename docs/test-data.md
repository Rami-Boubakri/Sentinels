# Synthetic Test Data & Scale Profiles

Sentinels ships a deterministic synthetic portfolio generator (`sentinels.seeds.synthetic`) for QA, load testing, and performance verification without touching production banking records.

## Why synthetic data (enterprise banking practice)

Commercial banks and credit-risk teams avoid copying production customer tables into development, staging, or CI environments:

- **Privacy & compliance:** Both GDPR (Art. 5, 25) and Tunisian Organic Law No. 2004-63 on Personal Data Protection prohibit unnecessary duplication of customer PII in non-production environments.
- **Deterministic reproducibility:** Using an explicit PRNG seed (`--seed 42`) guarantees that every developer, CI run, and load benchmark exercises the exact same portfolio, distributions, and edge cases.
- **Controlled volume tiers:** Separate profiles let smoke/E2E suites stay fast (`demo`), interactive demos and load tests feel realistic (`large`), and database query plans get verified under high cardinality (`stress`).
- **Regulatory & referential consistency:** Generated records obey BCT Circular 91-24 / 2023-02 asset classification rules, IFRS 9 staging, foreign-key integrity across tickets/reports/actions, and the SHA-256/HMAC audit hash chain.

All synthetic customer IDs are prefixed with `SYN-` to keep them visually and programmatically distinct from the 7 fixed `CUST-` demo fixtures. No real companies or individuals are intentionally represented.

## Available profiles

| Profile | Synthetic customers | Demo fixtures | Synthetic tickets | Quarantined events | Intended use |
|---|---:|---:|---:|---:|---|
| `demo` (default) | 0 | 7 | 0 | 0 | Fast local quickstart, unit/integration tests, Playwright E2E |
| `large` | 500 | 7 | 180 | 15 | Realistic UI exploration, pagination & filtering, HTTP load testing |
| `stress` | 5,000 | 7 | 1,000 | 40 | Query-plan verification, index effectiveness, high-volume stress testing |

Every profile preserves the 7 fixed `CUST-` customers and 10 demo accounts so `scripts/docker_smoke.py` and `scripts/demo_scenarios.py` remain runnable under any profile.

## Usage

### Local CLI
```bash
cd backend
uv run python -m sentinels.seeds --profile large --seed 42
uv run python -m sentinels.seeds --profile stress --seed 42
```

### Docker Compose
Set `SEED_PROFILE=large` (and optionally `SEED_RANDOM_SEED=42`) in `.env`, then start on a fresh volume:
```bash
docker compose down -v
docker compose up --build -d --wait
```

Seeding is idempotent: re-running with the same profile skips synthetic generation if `SYN-*` records for that profile are already present.

## Statistical design

- **Geography:** 12 Tunisian governorates weighted by commercial banking activity (Tunis 28%, Sfax 18%, Sousse 13%, Nabeul 9%, Bizerte 8%, Monastir 7%, Gabes 5%, Ben Arous 4%, Ariana 4%, Kairouan 2%, Gafsa 1%, Medenine 1%).
- **Sectors:** 10 sectors weighted like a Tunisian corporate/SME loan book (Textile & Apparel, Agri-Food & Olive Oil, Tourism & Hospitality, Construction & Real Estate, Retail & Distribution, Logistics & Transport, Mechanical & Electrical, ICT & Services, Phosphates & Chemicals, Energy & Renewables).
- **Segments & exposures (TND):** Log-normal exposure distributions calibrated per segment — `GGEI` (22% of count, median ~8M TND, 2M–65M), `TPME` (63%, median ~450K TND, 50K–4M), and `RETAIL` (15%, median ~45K TND, 5K–250K).
- **BCT classification ↔ DPD ↔ IFRS 9 Stage ↔ Provisioning:**
  - **Class 0 (62%):** DPD 0 → IFRS 9 Stage 1, provisioning 1–2%, PD 0.5–2.5%, recovery `none`.
  - **Class 1 (18%):** DPD 1–89 → IFRS 9 Stage 2, provisioning 5–12%, PD 4–15%, `on_watchlist=true`.
  - **Class 2 (9%):** DPD 90–179 → IFRS 9 Stage 3, provisioning 20–35%, PD 25–50%, recovery `amicable`.
  - **Class 3 (7%):** DPD 180–359 → IFRS 9 Stage 3, provisioning 50–65%, PD 55–80%, recovery `amicable` / `litigation`.
  - **Class 4 (4%):** DPD ≥ 360 → IFRS 9 Stage 3, provisioning 85–100%, PD 85–100%, recovery `litigation` / `write_off`.
- **Deliberate edge cases:** `SYN-0001` (48M TND GGEI Stage 2 concentration), `SYN-0002` (unsecured / zero-collateral line), `SYN-0003` (>99% credit-limit utilisation), and `SYN-0004` (cured Stage 1 carrying historical watchlist flag).
- **Tickets, SLA mix & audit chain:** Historical tickets span 12–24 months across all 7 departments with an intentional SLA mix (`met`, `on_track`, `at_risk`, `breached`). Every generated ticket writes a hash-chained (and HMAC-signed when configured) `audit_logs` entry so `GET /api/v1/audit/verify` reports `valid: true`.

## Reference benchmark (local PostgreSQL 16, single uvicorn worker)

| Profile | Seed time | `GET /customers` p50 | `GET /tickets` p50 | `GET /dashboards/unified` p50 | Load test (20 users, 800 reqs) |
|---|---:|---:|---:|---:|---|
| `large` (507 customers, 180 tickets) | 1.4 s | 15.1 ms | 8.9 ms | 11.6 ms | 100.00% success, 126.7 req/s, p95 278.9 ms |
| `stress` (5,007 customers, 1,000 tickets) | 4.0 s | 18.6 ms | 12.4 ms | 18.6 ms | 100.00% success, 123.1 req/s, p95 293.0 ms |
