from __future__ import annotations

import os

# Tests never read a developer's local .env (rate limits, Redis, secrets, etc.).
os.environ["SENTINELS_ENV_FILE"] = ""
for _var in (
    "APP_ENV",
    "SECRET_KEY",
    "REDIS_URL",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "SEED_PROFILE",
    "SEED_RANDOM_SEED",
    "RATE_LIMIT_LOGIN_PER_MINUTE",
    "RATE_LIMIT_USER_PER_MINUTE",
    "RATE_LIMIT_IP_PER_MINUTE",
    "RATE_LIMIT_PAYLOAD_LAB_PER_MINUTE",
):
    os.environ.pop(_var, None)
# Tests never reuse DATABASE_URL from the shell: they drop and recreate tables.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://sentinels:sentinels@localhost:5432/sentinels_test"
)
if not os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Refusing to run tests against a database whose name does not end in _test")
os.environ["PIPELINE_SYNC"] = "true"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["LOG_JSON"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["SEED_DEMO_PASSWORD"] = "Test-Passw0rd!"
os.environ["AUDIT_HMAC_KEY"] = "test-hmac-key"

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from sentinels.config import get_settings  # noqa: E402

get_settings.cache_clear()

import sentinels.models  # noqa: E402,F401
from sentinels.db import Base, SessionLocal, configure_engine  # noqa: E402
from sentinels.security.rate_limit import limiter  # noqa: E402

PASSWORD = "Test-Passw0rd!"

SCENARIOS = [
    (
        "CUST-XYZ-001",
        "early_warning",
        "Direction Regionale Sfax flags XYZ Industries SA, textile corporate in the GGEI portfolio. Outstanding loan "
        "TND 12M. 2 missed installments at 45 DPD, account turnover down 35% over 6 months, late filing of audited "
        "statements (Q3 overdue by 60 days). Tunisian textile sector under macro stress.",
    ),
    (
        "CUST-SAM-003",
        "default",
        "Samir Logistics Group has formally defaulted on loan TND 8.5M. Current DPD: 127 days. Owner is reachable but "
        "uncooperative. Collateral coverage ratio: 62.4% - below the 80% BCT minimum.",
    ),
    (
        "CUST-BAC-004",
        "regulatory_inquiry",
        "BCT has issued Circular 2025-04 updating provisioning rules for Stage 2 construction loans above TND 10M. "
        "Ben Ali Construction SA (loan TND 22M, Stage 1, DPD 0) must be reviewed for pre-emptive reclassification.",
    ),
    (
        "CUST-GFE-006",
        "early_warning",
        "Direction Donnees Analytiques flagged Green Future Energy SA: 7 large cash withdrawals totalling TND 920K, "
        "revenue inflows delayed by 45 days, loan TND 15M now at DPD 18, two of three directors replaced.",
    ),
    (
        "CUST-OPT-007",
        "voluntary_restructuring",
        "Optima Retail Group (SME, loan TND 1.2M) proactively requests a 6-month principal moratorium. Revenue dropped "
        "28% after a competing mall opened. Current DPD: 0, the owner is cooperative.",
    ),
]


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    engine = configure_engine(os.environ["DATABASE_URL"])
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    from sentinels.seeds.__main__ import seed

    seed()
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _reset_limits() -> None:
    limiter.reset()


@pytest.fixture(scope="session")
def app():  # type: ignore[no-untyped-def]
    from sentinels.main import create_app

    return create_app()


@pytest.fixture()
def client(app) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    with TestClient(app) as c:
        yield c


def token_for(client: TestClient, username: str, password: str = PASSWORD) -> str:
    r = client.post("/api/v1/auth/token", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return str(r.json()["access_token"])


@pytest.fixture()
def auth(client: TestClient):  # type: ignore[no-untyped-def]
    cache: dict[str, dict[str, str]] = {}

    def headers(username: str) -> dict[str, str]:
        if username not in cache:
            cache[username] = {"Authorization": f"Bearer {token_for(client, username)}"}
        return cache[username]

    return headers


@pytest.fixture()
def db():  # type: ignore[no-untyped-def]
    s = SessionLocal()
    yield s
    s.close()


def submit(
    client: TestClient, headers: dict[str, str], customer: str, event_type: str, details: str, **extra
):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "source": "demo",
            "customer_id": customer,
            "event_type": event_type,
            "details": details,
            **extra,
        },
    )
