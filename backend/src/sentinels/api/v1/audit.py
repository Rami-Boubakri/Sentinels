from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from sentinels.core import audit
from sentinels.core.deps import Principal, require_roles
from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.models import AuditLog
from sentinels.schemas.api import AuditOut, AuditPage, VerifyOut

router = APIRouter()
_oversight = require_roles(Role.ADMIN, Role.AUDITOR)


@router.get("", response_model=AuditPage)
def list_audit(
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(50, ge=1, le=200),
    ticket_id: int | None = Query(None, ge=1, le=2_147_483_647),
    department_id: str | None = None,
    actor: str | None = None,
    event_type: str | None = None,
    db: Session = Depends(get_db),
    _: Principal = Depends(_oversight),
) -> AuditPage:
    q = db.query(AuditLog)
    if ticket_id is not None:
        q = q.filter(AuditLog.ticket_id == ticket_id)
    if department_id:
        q = q.filter(AuditLog.department_id == department_id)
    if actor:
        q = q.filter(AuditLog.actor == actor)
    if event_type:
        q = q.filter(AuditLog.event_type == event_type)
    total = q.count()
    rows = q.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return AuditPage(
        items=[AuditOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size
    )


@router.get("/verify", response_model=VerifyOut)
def verify(db: Session = Depends(get_db), user: Principal = Depends(_oversight)) -> VerifyOut:
    result = audit.verify_chain(db)
    audit.record(
        db,
        "audit_verified",
        "audit",
        "chain",
        actor=user.username,
        actor_role=user.role,
        details={
            "valid": result.valid,
            "checked": result.checked,
            "first_invalid_id": result.first_invalid_id,
        },
    )
    db.commit()
    return VerifyOut(**result.__dict__)
