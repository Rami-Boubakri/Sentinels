from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.core import audit
from sentinels.core.deps import Principal, client_ip, get_current_user
from sentinels.core.passwords import verify_password
from sentinels.core.tokens import create_access_token
from sentinels.db import get_db
from sentinels.models import User
from sentinels.schemas.api import TokenOut, UserOut
from sentinels.security.rate_limit import limiter

router = APIRouter()


@router.post("/token", response_model=TokenOut)
def login(
    request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
) -> TokenOut:
    ip = client_ip(request)
    allowed, retry = limiter.hit(f"login:{ip}", get_settings().rate_limit_login_per_minute)
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts", headers={"Retry-After": str(retry)}
        )
    user = db.query(User).filter(User.username == form.username).one_or_none()
    if (
        not verify_password(form.password, user.hashed_password if user else None)
        or not user
        or not user.is_active
    ):
        audit.record(
            db,
            "login_failed",
            "user",
            form.username[:64],
            actor=form.username[:64],
            actor_role="anonymous",
            details={"ip": ip},
        )
        db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user.last_login_at = datetime.now(UTC)
    audit.record(
        db,
        "login_succeeded",
        "user",
        user.username,
        actor=user.username,
        actor_role=user.role,
        department_id=user.department_id,
        details={"ip": ip},
    )
    db.commit()
    token, expires = create_access_token(user.username, user.role, user.department_id)
    return TokenOut(access_token=token, expires_in=expires, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: Principal = Depends(get_current_user)) -> UserOut:
    return UserOut(
        username=user.username, full_name=user.full_name, role=user.role, department_id=user.department_id
    )
