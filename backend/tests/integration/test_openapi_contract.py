from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_documents_error_responses(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "401" in paths["/api/v1/tickets"]["get"]["responses"]
    assert "403" in paths["/api/v1/reports/{report_id}/approve"]["post"]["responses"]
    assert "423" in paths["/api/v1/auth/login"]["post"]["responses"]
    assert "423" in paths["/api/v1/auth/token"]["post"]["responses"]
    stream = paths["/api/v1/stream/events"]["get"]["responses"]["200"]["content"]
    assert "text/event-stream" in stream
    # Cached schema is returned on subsequent calls.
    assert client.get("/openapi.json").json() == schema


def test_out_of_range_ids_are_rejected_with_422(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    big = 9223372036854775808
    h = auth("admin")
    assert client.get(f"/api/v1/tickets/{big}", headers=h).status_code == 422
    assert client.get(f"/api/v1/reports/{big}", headers=h).status_code == 422
    assert client.post(f"/api/v1/reports/{big}/approve", headers=h, json={}).status_code == 422
    assert client.post(f"/api/v1/reports/{big}/reject", headers=h, json={"reason": "nope"}).status_code == 422
    assert client.post(f"/api/v1/reports/{big}/retry", headers=h).status_code == 422
    assert client.patch(f"/api/v1/reports/{big}", headers=h, json={"content": {}}).status_code == 422
    assert client.post(f"/api/v1/security/quarantine/{big}/dismiss", headers=h).status_code == 422
    assert client.post(f"/api/v1/security/quarantine/{big}/release", headers=h).status_code == 422
    assert client.get(f"/api/v1/tickets?page={big}", headers=h).status_code == 422
    assert client.get(f"/api/v1/audit?ticket_id={big}", headers=h).status_code == 422
    assert client.get("/api/v1/tickets/0", headers=h).status_code == 422


def test_invalid_report_edit_content_returns_422(client: TestClient, auth) -> None:  # type: ignore[no-untyped-def]
    h = auth("admin")
    from tests.conftest import SCENARIOS, submit

    customer, event_type, details = SCENARIOS[0]
    ticket_id = submit(client, auth("operator"), customer, event_type, details).json()["ticket_id"]
    ticket = client.get(f"/api/v1/tickets/{ticket_id}", headers=h).json()
    target = next(r for r in ticket["reports"] if r["status"] == "pending_review")
    r = client.patch(f"/api/v1/reports/{target['id']}", headers=h, json={"content": {}})
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], list)
