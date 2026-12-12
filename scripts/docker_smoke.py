"""Smoke test for a running stack: health, frontend, login, one scenario, audit chain.

Usage: python3 scripts/docker_smoke.py [--api http://localhost:8000] [--web http://localhost:3000]
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request


def req(url: str, data: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    r = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data else "GET")
    with urllib.request.urlopen(r, timeout=30) as res:  # noqa: S310 - local URLs only
        body = res.read()
        return json.loads(body) if body and res.headers.get_content_type() == "application/json" else {"status": res.status}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--web", default="http://localhost:3000")
    ap.add_argument("--password", default="Sentinels!Demo2026")
    a = ap.parse_args()
    for _ in range(60):
        try:
            req(a.api + "/health")
            break
        except OSError:
            time.sleep(2)
    print("health:", req(a.api + "/health"))
    print("frontend /login:", req(a.web + "/login"))
    form = urllib.parse.urlencode({"username": "operator", "password": a.password}).encode()
    token = req(a.api + "/api/v1/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    event = {"source": "dashboard", "customer_id": "CUST-XYZ-001", "event_type": "early_warning",
             "details": "2 missed installments, 45 days past due, turnover down 35% over six months."}
    ticket_id = req(a.api + "/api/v1/events", json.dumps(event).encode(), auth)["ticket_id"]
    for _ in range(30):
        ticket = req(f"{a.api}/api/v1/tickets/{ticket_id}", headers=auth)
        if ticket["reports"]:
            break
        time.sleep(1)
    assert ticket["reports"], "no agent reports produced"
    print(f"ticket {ticket_id}: {len(ticket['reports'])} reports, status {ticket['status']}")
    form = urllib.parse.urlencode({"username": "auditor", "password": a.password}).encode()
    atok = req(a.api + "/api/v1/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]
    verify = req(a.api + "/api/v1/audit/verify", headers={"Authorization": f"Bearer {atok}"})
    assert verify["valid"], verify
    print("audit chain:", verify)
    print("SMOKE OK")


if __name__ == "__main__":
    main()
