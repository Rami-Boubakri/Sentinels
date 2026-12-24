from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    "url",
    [
        "/api/v1/security/quarantine?status_filter=%00abc",
        "/api/v1/tickets?event_type=%00",
        "/api/v1/tickets?status=a%00b",
    ],
)
def test_nul_in_query_is_rejected_with_422(client, auth, url) -> None:  # type: ignore[no-untyped-def]
    r = client.get(url, headers=auth("admin"))
    assert r.status_code == 422
    assert r.json()["detail"][0]["msg"] == "NUL characters are not allowed in the URL"


def test_normal_filters_still_work(client, auth) -> None:  # type: ignore[no-untyped-def]
    assert (
        client.get("/api/v1/security/quarantine?status_filter=quarantined", headers=auth("admin")).status_code
        == 200
    )
