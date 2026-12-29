from __future__ import annotations

from collections.abc import Iterator

import jwt
import pytest
from fastapi.testclient import TestClient

from sentinels.config import INSECURE_DEFAULT_SECRET, get_settings
from tests.conftest import PASSWORD


@pytest.fixture()
def blank_secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Mimic a `.env` copied from `.env.example`, where `SECRET_KEY=` is empty."""
    monkeypatch.setenv("SECRET_KEY", "")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def test_login_works_when_secret_key_is_blank(blank_secret: None, client: TestClient) -> None:
    assert get_settings().secret_key == INSECURE_DEFAULT_SECRET
    r = client.post("/api/v1/auth/token", data={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    s = get_settings()
    claims = jwt.decode(
        token, s.secret_key, algorithms=[s.jwt_algorithm], audience=s.jwt_audience, issuer=s.jwt_issuer
    )
    assert claims["sub"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
