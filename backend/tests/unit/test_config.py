from pathlib import Path

import pytest
from pydantic import ValidationError

from sentinels.config import INSECURE_DEFAULT_SECRET, Settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://localhost:3000", ["http://localhost:3000"]),
        ("http://a.test, http://b.test", ["http://a.test", "http://b.test"]),
        ('["http://a.test"]', ["http://a.test"]),
    ],
)
def test_cors_origins_from_env(monkeypatch: pytest.MonkeyPatch, raw: str, expected: list[str]) -> None:
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings().cors_origins == expected


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_blank_secret_key_falls_back_to_dev_default(monkeypatch: pytest.MonkeyPatch, blank: str) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", blank)
    assert Settings().secret_key == INSECURE_DEFAULT_SECRET


def test_explicit_secret_key_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "a-real-secret-value-with-32-plus-chars")
    assert Settings().secret_key == "a-real-secret-value-with-32-plus-chars"


@pytest.mark.parametrize("blank", ["", "   "])
def test_production_rejects_blank_secret_key(monkeypatch: pytest.MonkeyPatch, blank: str) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", blank)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings()


def test_production_rejects_dev_default_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", INSECURE_DEFAULT_SECRET)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings()


def test_production_accepts_strong_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "p" * 48)
    assert Settings().secret_key == "p" * 48


def test_env_file_disabled_when_sentinels_env_file_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("RATE_LIMIT_LOGIN_PER_MINUTE=9999\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SENTINELS_ENV_FILE", "")
    assert Settings().rate_limit_login_per_minute == 10


def test_env_file_override_loads_explicit_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom = tmp_path / "custom.env"
    custom.write_text("RATE_LIMIT_LOGIN_PER_MINUTE=42\n", encoding="utf-8")
    monkeypatch.setenv("SENTINELS_ENV_FILE", str(custom))
    assert Settings().rate_limit_login_per_minute == 42
