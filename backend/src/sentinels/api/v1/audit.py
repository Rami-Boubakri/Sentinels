from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from sentinels.core import audit
from sentinels.core.deps import Principal, require_roles
from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.models import AuditLog
from sentinels.schemas.api import AuditOut, AuditPage, VerifyOut
from sentinels.services import exports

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


@router.get(
    "/export",
    response_class=Response,
    responses={
        200: {
            "description": "Verifiable audit bundle (JSON) or spreadsheet-safe CSV",
            "content": {
                "application/json": {"schema": {"type": "object"}},
                "text/csv": {"schema": {"type": "string"}},
            },
        }
    },
)
def export_audit(
    format: Literal["json", "csv"] = Query("json"),
    ticket_id: int | None = Query(None, ge=1, le=2_147_483_647),
    action: str | None = Query(None, max_length=64, description="Filter by audit event type"),
    limit: int = Query(exports.MAX_AUDIT_EXPORT_ROWS, ge=1, le=exports.MAX_AUDIT_EXPORT_ROWS),
    db: Session = Depends(get_db),
    user: Principal = Depends(_oversight),
) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="sentinels-audit-export.{format}"'}
    filters = {"ticket_id": ticket_id, "action": action, "limit": limit}
    if format == "csv":
        rows, truncated = exports.audit_rows(db, ticket_id=ticket_id, action=action, limit=limit)
        body = exports.audit_csv(rows)
        count = len(rows)
        response = Response(content=body, media_type="text/csv; charset=utf-8", headers=headers)
    else:
        bundle = exports.audit_bundle(db, user, ticket_id=ticket_id, action=action, limit=limit)
        count = bundle["entry_count"]
        truncated = bundle["truncated"]
        response = Response(
            content=exports.canonical_json(bundle), media_type="application/json", headers=headers
        )
    audit.record(
        db,
        "audit.exported",
        "audit",
        "export",
        actor=user.username,
        actor_role=user.role,
        ticket_id=ticket_id,
        details={"format": format, "entry_count": count, "truncated": truncated, **filters},
    )
    db.commit()
    return response
