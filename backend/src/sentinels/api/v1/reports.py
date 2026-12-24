from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from sentinels.core.deps import DbId, Principal, get_current_user
from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.models import Report
from sentinels.orchestrator.pipeline import dispatch, reanalyze
from sentinels.schemas.api import ActionOut, ApproveIn, EditIn, RejectIn, ReportOut
from sentinels.services import reports as svc

router = APIRouter()


@router.get("", response_model=list[ReportOut])
def list_reports(
    status: str | None = None,
    department_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> list[Report]:
    q = db.query(Report)
    if user.role == Role.DEPARTMENT_WORKER:
        q = q.filter(Report.department_id == user.department_id)
    elif department_id:
        q = q.filter(Report.department_id == department_id)
    if status:
        q = q.filter(Report.status == status)
    return q.order_by(Report.id.desc()).limit(limit).all()


@router.get("/{report_id}", response_model=ReportOut)
def get_report(
    report_id: DbId, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> Report:
    return svc.get_report_for(db, report_id, user, act=False)


@router.post("/{report_id}/approve", response_model=ActionOut)
def approve(
    report_id: DbId,
    body: ApproveIn,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> object:
    report = svc.get_report_for(db, report_id, user, act=True)
    return svc.approve(db, report, user, body.comment)


@router.post("/{report_id}/reject", status_code=202)
def reject(
    report_id: DbId,
    body: RejectIn,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> dict[str, object]:
    report = svc.get_report_for(db, report_id, user, act=True)
    svc.reject(db, report, user, body.reason)
    dispatch(reanalyze, report.id)
    return {"status": "reanalyzing", "report_id": report.id}


@router.post("/{report_id}/retry", status_code=202)
def retry(
    report_id: DbId, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> dict[str, object]:
    report = svc.get_report_for(db, report_id, user, act=True)
    svc.reject(db, report, user, "retry after analysis failure", retry=True)
    dispatch(reanalyze, report.id)
    return {"status": "reanalyzing", "report_id": report.id}


@router.patch("/{report_id}", response_model=ReportOut)
def edit(
    report_id: DbId, body: EditIn, db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> object:
    report = svc.get_report_for(db, report_id, user, act=True)
    return svc.edit(db, report, user, body.content)
