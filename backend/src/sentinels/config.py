"""Application settings loaded from environment variables (12-factor style)."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-only-insecure-secret-change-me-0123456789"  # noqa: S105  # nosec B105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore", case_sensitive=False)

    def __init__(self, **values: object) -> None:
        if "_env_file" not in values and "SENTINELS_ENV_FILE" in os.environ:
            env_file = os.environ["SENTINELS_ENV_FILE"].strip()
            values["_env_file"] = env_file or None
        super().__init__(**values)  # type: ignore[arg-type]

    project_name: str = "Sentinels API"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+psycopg://sentinels:sentinels@localhost:5432/sentinels"

    # Auth
    secret_key: str = INSECURE_DEFAULT_SECRET
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1, le=24 * 60)
    jwt_issuer: str = "sentinels"
    jwt_audience: str = "sentinels-console"
    refresh_token_expire_hours: int = Field(default=8, ge=1, le=24 * 30)
    refresh_cookie_name: str = "sentinels_refresh"
    # None = auto (Secure flag only when APP_ENV=production, i.e. served over HTTPS or localhost).
    refresh_cookie_secure: bool | None = None
    max_failed_logins: int = Field(default=5, ge=1, le=100)
    account_lockout_minutes: int = Field(default=15, ge=1, le=24 * 60)

    # Rate limiting backend. Empty = in-process sliding window.
    redis_url: str = ""

    # CORS / frontend
    # NoDecode: accept a plain comma-separated env value (CORS_ORIGINS=a,b) instead of requiring JSON.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # LLM
    llm_provider: Literal["auto", "mock", "groq"] = "auto"
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # Client-side Groq free-tier throttle defaults (~80% of 10 RPM / 8K TPM documented caps)
    groq_max_concurrency: int = Field(default=1, ge=1, le=16)
    groq_rpm: int = Field(default=6, ge=1, le=1000)
    groq_tpm: int = Field(default=6000, ge=500, le=1_000_000)
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = Field(default=3, ge=0, le=6)

    # Orchestration
    agent_max_workers: int = Field(default=4, ge=1, le=16)
    pipeline_sync: bool = False  # run the pipeline inline (tests / debugging)

    # Security layer
    rate_limit_ip_per_minute: int = Field(default=30, ge=1)
    rate_limit_user_per_minute: int = Field(default=10, ge=1)
    rate_limit_login_per_minute: int = Field(default=10, ge=1)
    injection_block_threshold: float = Field(default=0.5, gt=0, le=1)
    rate_limit_payload_lab_per_minute: int = Field(default=60, ge=1)
    injection_classifier: str = ""  # optional "package.module:callable"
    max_details_length: int = 8000

    # Audit
    audit_hmac_key: str = ""

    # Execution guardrails
    min_execution_confidence: float = Field(default=0.6, ge=0, le=1)

    # Seeding
    seed_demo_password: str = "Sentinels!Demo2026"  # noqa: S105
    seed_profile: Literal["demo", "large", "stress"] = "demo"
    seed_random_seed: int = 42

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            if value.strip().startswith("["):
                return json.loads(value)
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @field_validator("secret_key", mode="before")
    @classmethod
    def _blank_secret_uses_default(cls, value: object) -> object:
        # `.env.example` ships `SECRET_KEY=`; an empty or whitespace-only value means "unset".
        # Production still rejects the default in `_production_guard`.
        if value is None or (isinstance(value, str) and not value.strip()):
            return INSECURE_DEFAULT_SECRET
        return value

    @model_validator(mode="after")
    def _production_guard(self) -> Settings:
        if self.app_env == "production":
            if self.secret_key == INSECURE_DEFAULT_SECRET or len(self.secret_key) < 32:
                raise ValueError(
                    "SECRET_KEY must be set to a random value of at least 32 characters in production"
                )
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are not allowed in production")
        return self

    @property
    def resolved_llm_provider(self) -> Literal["mock", "groq"]:
        if self.llm_provider == "auto":
            return "groq" if self.groq_api_key else "mock"
        return self.llm_provider

    @property
    def resolved_llm_model(self) -> str:
        return self.groq_model if self.resolved_llm_provider == "groq" else "mock"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
