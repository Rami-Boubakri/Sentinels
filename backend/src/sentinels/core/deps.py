"""FastAPI dependencies: authentication, RBAC and client identification."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Path, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.models import User

# Primary keys are 32-bit integers in PostgreSQL; reject out-of-range ids with 422 instead of a DB error.
DbId = Annotated[int, Path(ge=1, le=2_147_483_647)]

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


@dataclass(frozen=True)
class Principal:
    id: int
    username: str
    role: Role
    department_id: str | None
    full_name: str = ""

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

    @property
    def sees_all_departments(self) -> bool:
        return self.role in (Role.ADMIN, Role.OPERATOR, Role.AUDITOR)

    def can_access_department(self, department_id: str) -> bool:
        return self.sees_all_departments or self.department_id == department_id

    def can_act_on_department(self, department_id: str) -> bool:
        """Only admins and the owning department may review/act on a report."""
        return self.is_admin or (self.role == Role.DEPARTMENT_WORKER and self.department_id == department_id)


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Principal:
    if not token:
        raise _UNAUTHORIZED
    from sentinels.core.tokens import decode_access_token

    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError as exc:
        raise _UNAUTHORIZED from exc
    user = db.query(User).filter(User.username == claims["sub"]).one_or_none()
    if user is None or not user.is_active:
        raise _UNAUTHORIZED
    return Principal(user.id, user.username, Role(user.role), user.department_id, user.full_name)


def require_roles(*roles: Role) -> Callable[[Principal], Principal]:
    def checker(user: Principal = Depends(get_current_user)) -> Principal:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role for this action"
            )
        return user

    return checker


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
