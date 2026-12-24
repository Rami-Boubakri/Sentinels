"""HTTP load benchmark for the Sentinels API.

Runs concurrent virtual users against the health check, customer portfolio, ticket list and
the Payload Lab analysis endpoint, then reports success rate, throughput and latency percentiles.

Usage (from backend/):
    uv run python scripts/load_test.py [--api http://localhost:8000] [--users 20] [--requests 800]

The script signs in once as the demo operator (password from --password or DEMO_PASSWORD,
default the documented demo password). Read-only endpoints are used, so it is safe to run
against a demo environment; do not point it at production.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field

import httpx


@dataclass
class Sample:
    endpoint: str
    status: int
    ms: float
    ok: bool


@dataclass
class Results:
    samples: list[Sample] = field(default_factory=list)


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


async def worker(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    queue: asyncio.Queue[tuple[str, str, str, dict | None]],
    results: Results,
) -> None:
    while True:
        try:
            name, method, path, body = queue.get_nowait()
        except asyncio.QueueEmpty:
            return
        start = time.perf_counter()
        try:
            if method == "POST":
                res = await client.post(path, json=body, headers=headers)
            else:
                res = await client.get(path, headers=headers)
            status = res.status_code
        except httpx.HTTPError:
            status = 0
        ms = (time.perf_counter() - start) * 1000
        results.samples.append(Sample(name, status, ms, 200 <= status < 300))
        queue.task_done()


def build_workload(total: int) -> list[tuple[str, str, str, dict | None]]:
    mix: list[tuple[str, str, str, dict | None]] = [
        ("GET /health", "GET", "/health", None),
        ("GET /api/v1/customers", "GET", "/api/v1/customers?page_size=25", None),
        ("GET /api/v1/tickets", "GET", "/api/v1/tickets?page_size=25", None),
        (
            "POST /api/v1/security/analyze-payload",
            "POST",
            "/api/v1/security/analyze-payload",
            {"payload": "Customer reports two missed instalments and a drop in account turnover."},
        ),
    ]
    return [mix[i % len(mix)] for i in range(total)]


async def run(args: argparse.Namespace) -> int:
    base = args.api.rstrip("/")
    limits = httpx.Limits(max_connections=args.users, max_keepalive_connections=args.users)
    async with httpx.AsyncClient(base_url=base, timeout=30, limits=limits) as client:
        login = await client.post(
            "/api/v1/auth/token", data={"username": args.username, "password": args.password}
        )
        if login.status_code != 200:
            print(f"login failed: HTTP {login.status_code}", file=sys.stderr)
            return 2
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Warm-up: fill caches and connection pools without counting the samples.
        warm: asyncio.Queue[tuple[str, str, str, dict | None]] = asyncio.Queue()
        for item in build_workload(args.users * 2):
            warm.put_nowait(item)
        await asyncio.gather(*(worker(client, headers, warm, Results()) for _ in range(args.users)))

        queue: asyncio.Queue[tuple[str, str, str, dict | None]] = asyncio.Queue()
        for item in build_workload(args.requests):
            queue.put_nowait(item)
        results = Results()
        start = time.perf_counter()
        await asyncio.gather(*(worker(client, headers, queue, results) for _ in range(args.users)))
        elapsed = time.perf_counter() - start

    by_endpoint: dict[str, list[Sample]] = defaultdict(list)
    for s in results.samples:
        by_endpoint[s.endpoint].append(s)

    def row(name: str, samples: list[Sample]) -> str:
        lat = [s.ms for s in samples]
        ok = sum(s.ok for s in samples)
        rate = 100 * ok / len(samples) if samples else 0.0
        return (
            f"{name:<40} {len(samples):>6} {rate:>8.2f}% {statistics.mean(lat) if lat else 0:>8.1f} "
            f"{percentile(lat, 0.50):>8.1f} {percentile(lat, 0.95):>8.1f} {percentile(lat, 0.99):>8.1f} "
            f"{max(lat) if lat else 0:>8.1f}"
        )

    print(f"Load test: {args.users} concurrent users, {len(results.samples)} requests, {elapsed:.2f} s")
    print(
        f"{'endpoint':<40} {'reqs':>6} {'success':>9} {'avg ms':>8} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'max ms':>8}"
    )
    for name in sorted(by_endpoint):
        print(row(name, by_endpoint[name]))
    print(row("TOTAL", results.samples))
    ok = sum(s.ok for s in results.samples)
    success = 100 * ok / len(results.samples) if results.samples else 0.0
    print(f"throughput: {len(results.samples) / elapsed:.1f} req/s   overall success rate: {success:.2f}%")
    failures = defaultdict(int)
    for s in results.samples:
        if not s.ok:
            failures[(s.endpoint, s.status)] += 1
    for (endpoint, status), n in sorted(failures.items()):
        print(f"  failure: {endpoint} -> HTTP {status} x{n}")
    return 0 if success >= args.min_success else 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default=os.environ.get("API_URL", "http://localhost:8000"))
    ap.add_argument("--users", type=int, default=20, help="concurrent virtual users")
    ap.add_argument("--requests", type=int, default=800, help="total measured requests")
    ap.add_argument("--username", default="operator")
    ap.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", "Sentinels!Demo2026"))
    ap.add_argument("--min-success", type=float, default=99.0, help="exit non-zero below this success rate")
    args = ap.parse_args()
    if args.users < 1 or args.requests < 1:
        ap.error("--users and --requests must be positive")
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
