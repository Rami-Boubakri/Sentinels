"""Idempotent seed CLI: python -m sentinels.seeds [--profile demo|large|stress] [--seed 42]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import cast

from sentinels.config import get_settings
from sentinels.core.passwords import hash_password
from sentinels.db import SessionLocal
from sentinels.models import Customer, Department, User
from sentinels.seeds.synthetic import PROFILES, SeedProfile, seed_synthetic_profile

DATA = Path(__file__).parent / "data"


def load(name: str) -> list[dict[str, object]]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed(profile: SeedProfile | None = None, seed_value: int | None = None) -> dict[str, int]:
    settings = get_settings()
    active_profile = profile or settings.seed_profile
    active_seed = settings.seed_random_seed if seed_value is None else seed_value
    if active_profile not in PROFILES:
        raise ValueError(f"Unknown seed profile {active_profile!r}; expected one of {sorted(PROFILES)}")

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
                for key, value in u.items():
                    setattr(user, key, value)
                user.hashed_password = password_hash
        db.flush()

        syn_stats = (
            seed_synthetic_profile(db, profile=active_profile, seed=active_seed)
            if active_profile != "demo"
            else {"customers": 0, "tickets": 0, "reports": 0, "actions": 0, "quarantined": 0, "audit_logs": 0}
        )
        db.commit()
        totals = {
            "departments": db.query(Department).count(),
            "customers": db.query(Customer).count(),
            "users": db.query(User).count(),
            **{f"synthetic_{k}": v for k, v in syn_stats.items()},
        }
        extra = (
            f" (+{syn_stats['customers']} syn customers, +{syn_stats['tickets']} tickets, "
            f"+{syn_stats['reports']} reports, +{syn_stats['audit_logs']} audit logs)"
            if syn_stats["customers"] or syn_stats["tickets"]
            else ""
        )
        print(
            f"seeded ({active_profile}, seed={active_seed}): {totals['departments']} departments, "
            f"{totals['customers']} customers, {totals['users']} users{extra}"
        )
        return totals
    finally:
        db.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Seed Sentinels database with demo or synthetic profiles.")
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        default=None,
        help="Seed profile (defaults to SEED_PROFILE env var or 'demo').",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Deterministic PRNG seed for synthetic profiles (defaults to SEED_RANDOM_SEED or 42).",
    )
    args = parser.parse_args(argv)
    seed(profile=cast(SeedProfile | None, args.profile), seed_value=args.seed)


if __name__ == "__main__":
    main()
