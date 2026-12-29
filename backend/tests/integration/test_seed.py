from sqlalchemy import select
from sqlalchemy.orm import Session

import sentinels.db as db_mod
from sentinels.core.audit import verify_chain
from sentinels.core.passwords import verify_password
from sentinels.db import SessionLocal
from sentinels.domain import Role
from sentinels.models import Action, Customer, InputEvent, QuarantinedEvent, Report, Ticket, User
from sentinels.seeds.__main__ import seed
from sentinels.seeds.synthetic import seed_synthetic_profile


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


def test_synthetic_seed_referential_integrity_and_audit_chain() -> None:
    conn = db_mod.engine.connect()
    tx = conn.begin()
    try:
        db = Session(bind=conn)
        stats = seed_synthetic_profile(
            db, profile="large", seed=42, customer_count=30, ticket_count=20, quarantine_count=4
        )
        assert stats["customers"] == 30
        assert stats["tickets"] == 20
        assert stats["reports"] >= 40
        assert stats["quarantined"] == 4
        assert stats["audit_logs"] == 21  # 1 portfolio load + 20 tickets

        # Referential integrity & DPD consistency
        syn_tickets = db.query(Ticket).filter(Ticket.customer_id.like("SYN-%")).all()
        assert len(syn_tickets) == 20
        depts_seen: set[str] = set()
        for t in syn_tickets:
            assert db.get(Customer, t.customer_id) is not None
            ev = db.query(InputEvent).filter(InputEvent.ticket_id == t.id).one()
            assert "DPD:" in ev.details
            reps = db.query(Report).filter(Report.ticket_id == t.id).all()
            assert len(reps) >= 2
            for r in reps:
                depts_seen.add(r.department_id)
                if r.status in ("executed", "blocked"):
                    assert db.query(Action).filter(Action.report_id == r.id).one() is not None
        assert len(depts_seen) >= 4
        assert db.query(QuarantinedEvent).filter(QuarantinedEvent.customer_id.like("SYN-%")).count() == 4

        # Idempotent on second call
        second = seed_synthetic_profile(
            db, profile="large", seed=42, customer_count=30, ticket_count=20, quarantine_count=4
        )
        assert second["customers"] == 0
        assert second["tickets"] == 0

        # Cryptographic audit hash chain remains 100% valid
        ver = verify_chain(db)
        assert ver.valid is True, ver.reason
        db.close()
    finally:
        tx.rollback()
        conn.close()


def test_large_seed_quarantine_findings_and_report_content_match_ui_schema() -> None:
    conn = db_mod.engine.connect()
    tx = conn.begin()
    try:
        db = Session(bind=conn)
        seed_synthetic_profile(
            db, profile="large", seed=42, customer_count=20, ticket_count=12, quarantine_count=6
        )
        q_rows = db.scalars(select(QuarantinedEvent)).all()
        assert len(q_rows) >= 6
        for q in q_rows:
            assert isinstance(q.findings, list) and len(q.findings) >= 1
            for f in q.findings:
                assert isinstance(f.get("tier_name"), str) and f["tier_name"]
                assert isinstance(f.get("signature"), str) and f["signature"]
                assert isinstance(f.get("tier"), int)
        sample_reports = db.scalars(select(Report).where(Report.status != "analysis_failed").limit(20)).all()
        assert sample_reports
        for r in sample_reports:
            assert isinstance(r.content.get("analysis"), str) and r.content["analysis"]
            assert isinstance(r.content.get("proposed_action"), str) and r.content["proposed_action"]
            assert isinstance(r.content.get("key_factors"), list)
    finally:
        tx.rollback()
        conn.close()
