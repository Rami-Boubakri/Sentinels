"""Smoke test for a running stack: health, frontend, login, one scenario, audit chain.

Usage: python3 scripts/docker_smoke.py [--api http://localhost:8000] [--web http://localhost:3000]
"""

from __future__ import annotations

import argparse
import http.client
import json
import time
import urllib.parse


def open_http(
    url: str, data: bytes | None = None, headers: dict[str, str] | None = None, timeout: float = 30
):
    """Open an http(s) URL only; any other scheme (e.g. file://) is rejected before connecting."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"Only http:// and https:// URLs are supported: {url!r}")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname, port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn.request("POST" if data is not None else "GET", path, body=data, headers=headers or {})
    return conn, conn.getresponse()


def req(url: str, data: bytes | None = None, headers: dict[str, str] | None = None) -> dict:
    conn, res = open_http(url, data, headers)
    try:
        if res.status >= 400:
            raise OSError(f"HTTP {res.status} from {url}")
        body = res.read()
        ctype = (res.getheader("Content-Type") or "").split(";")[0].strip()
        return json.loads(body) if body and ctype == "application/json" else {"status": res.status}
    finally:
        conn.close()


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
    token = req(a.api + "/api/v1/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})[
        "access_token"
    ]
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    event = {
        "source": "dashboard",
        "customer_id": "CUST-XYZ-001",
        "event_type": "early_warning",
        "details": "2 missed installments, 45 days past due, turnover down 35% over six months.",
    }
    ticket_id = req(a.api + "/api/v1/events", json.dumps(event).encode(), auth)["ticket_id"]
    for _ in range(30):
        ticket = req(f"{a.api}/api/v1/tickets/{ticket_id}", headers=auth)
        if ticket["reports"]:
            break
        time.sleep(1)
    assert ticket["reports"], "no agent reports produced"
    print(f"ticket {ticket_id}: {len(ticket['reports'])} reports, status {ticket['status']}")
    form = urllib.parse.urlencode({"username": "auditor", "password": a.password}).encode()
    atok = req(a.api + "/api/v1/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})[
        "access_token"
    ]
    verify = req(a.api + "/api/v1/audit/verify", headers={"Authorization": f"Bearer {atok}"})
    assert verify["valid"], verify
    print("audit chain:", verify)
    print("SMOKE OK")


if __name__ == "__main__":
    main()
