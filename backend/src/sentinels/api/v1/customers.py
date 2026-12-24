from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from sentinels.core.deps import Principal, get_current_user
from sentinels.db import get_db
from sentinels.services import customers as svc

router = APIRouter()


@router.get("")
def list_customers(
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(25, ge=1, le=100),
    search: str | None = Query(None, max_length=100),
    segment: str | None = Query(None, max_length=16),
    region: str | None = Query(None, max_length=64),
    stage: int | None = Query(None, ge=1, le=3, description="IFRS 9 stage"),
    ifrs9_stage: int | None = Query(None, ge=1, le=3, description="Alias of 'stage'"),
    min_exposure: float | None = Query(None, ge=0, le=1e15),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> dict[str, Any]:
    """Paginated customer list with risk enrichment and portfolio summary for the filtered set."""
    # 'ifrs9_stage' is an alias of 'stage'; when both are given they must agree, otherwise nothing matches.
    if stage is not None and ifrs9_stage is not None and stage != ifrs9_stage:
        stage = 0  # no customer has stage 0, so the result set is empty
    return svc.list_customers(
        db,
        user,
        page=page,
        page_size=page_size,
        search=search,
        segment=segment,
        region=region,
        stage=stage if stage is not None else ifrs9_stage,
        min_exposure=min_exposure,
    )


@router.get("/analytics/summary")
def analytics_summary(
    db: Session = Depends(get_db), user: Principal = Depends(get_current_user)
) -> dict[str, Any]:
    """Portfolio risk metrics grouped by IFRS 9 stage, segment and region."""
    return svc.analytics_summary(db, user)


@router.get("/{customer_id}")
def customer_detail(
    customer_id: Annotated[str, Path(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")],
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
) -> dict[str, Any]:
    """Customer 360 dossier: profile, linked tickets, department reports and execution actions."""
    dossier = svc.customer_360(db, user, customer_id)
    if dossier is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    return dossier
