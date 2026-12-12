from sqlalchemy import select

from sentinels.core.passwords import verify_password
from sentinels.db import SessionLocal
from sentinels.domain import Role
from sentinels.models import User
from sentinels.seeds.__main__ import seed


def test_seed_resets_demo_users() -> None:
    seed()
    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.username == "risque")).one()
        user.hashed_password = "tampered"
        user.role = Role.ADMIN
        db.commit()
    seed()
    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.username == "risque")).one()
        assert user.role == Role.DEPARTMENT_WORKER
        assert verify_password("Test-Passw0rd!", user.hashed_password)
