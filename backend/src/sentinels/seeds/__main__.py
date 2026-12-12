"""Idempotent demo seed: python -m sentinels.seeds"""

from __future__ import annotations

import json
from pathlib import Path

from sentinels.config import get_settings
from sentinels.core.passwords import hash_password
from sentinels.db import SessionLocal
from sentinels.models import Customer, Department, User

DATA = Path(__file__).parent / "data"


def load(name: str) -> list[dict[str, object]]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        for d in load("departments.json"):
            if not db.get(Department, d["id"]):
                db.add(Department(**d))
        db.flush()
        for c in load("customers.json"):
            if not db.get(Customer, c["id"]):
                db.add(Customer(**c))
        password_hash = hash_password(settings.seed_demo_password)
        for u in load("users.json"):
            user = db.query(User).filter(User.username == u["username"]).first()
            if user is None:
                db.add(User(hashed_password=password_hash, **u))
            else:
                # Keep demo accounts in sync with the seed file and SEED_DEMO_PASSWORD on every run.
                for key, value in u.items():
                    setattr(user, key, value)
                user.hashed_password = password_hash
        db.commit()
        print(
            f"seeded: {db.query(Department).count()} departments, {db.query(Customer).count()} customers, "
            f"{db.query(User).count()} users"
        )
    finally:
        db.close()


if __name__ == "__main__":
    seed()
