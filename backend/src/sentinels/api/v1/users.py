"""Admin-only user and access management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from sqlalchemy.orm import Session

from sentinels.core.deps import DbId, Principal, require_roles
from sentinels.db import get_db
from sentinels.domain import Role
from sentinels.services import users as users_service
from sentinels.services.users import DEPARTMENTS, USERNAME_RE, password_problems

router = APIRouter()


def _known_department(value: str | None) -> str | None:
    if value is not None and value not in DEPARTMENTS:
        raise ValueError("unknown department")
    return value


def _strong_password(value: str | None) -> str | None:
    if value is not None:
        problems = password_problems(value)
        if problems:
            raise ValueError("password must contain " + ", ".join(problems))
    return value


RoleName = Literal["admin", "operator", "auditor", "department_worker"]
_admin = require_roles(Role.ADMIN)


class UserAdminOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    department: str | None
    is_active: bool
    failed_login_attempts: int
    locked_until: datetime | None
    is_locked: bool
    active_sessions: int
    created_at: datetime
    last_login_at: datetime | None


class UserCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    role: RoleName
    department: str | None = Field(default=None, max_length=32)
    full_name: str = Field(default="", max_length=128)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip().lower()
        if not USERNAME_RE.match(value):
            raise ValueError(
                "username must be 3-64 characters: lowercase letters, digits, dot, underscore or hyphen"
            )
        return value

    @field_validator("department")
    @classmethod
    def _department(cls, value: str | None) -> str | None:
        return _known_department(value)

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        return _strong_password(value) or value

    @model_validator(mode="after")
    def _department_required(self) -> UserCreateIn:
        if self.role == "department_worker" and self.department is None:
            raise ValueError("a department is required for department analysts")
        return self


class UserUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: RoleName | None = None
    department: str | None = Field(default=None, max_length=32)
    is_active: StrictBool | None = None
    unlock: StrictBool | None = None
    new_password: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("department")
    @classmethod
    def _department(cls, value: str | None) -> str | None:
        return _known_department(value)

    @field_validator("new_password")
    @classmethod
    def _new_password(cls, value: str | None) -> str | None:
        return _strong_password(value)


@router.get("", response_model=list[UserAdminOut])
def list_users(db: Session = Depends(get_db), _: Principal = Depends(_admin)) -> list[UserAdminOut]:
    """List all accounts with lockout state and active session counts. Never returns password hashes."""
    return [UserAdminOut(**row) for row in users_service.list_users(db)]


@router.post("", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreateIn, db: Session = Depends(get_db), actor: Principal = Depends(_admin)
) -> UserAdminOut:
    """Create an account. The password must meet the strong password policy."""
    user = users_service.create_user(
        db,
        actor,
        username=body.username,
        password=body.password,
        role=body.role,
        department=body.department,
        full_name=body.full_name,
    )
    return UserAdminOut(**users_service.get_out(db, user))


@router.patch("/{user_id}", response_model=UserAdminOut)
def update_user(
    user_id: DbId,
    body: UserUpdateIn,
    db: Session = Depends(get_db),
    actor: Principal = Depends(_admin),
) -> UserAdminOut:
    """Change role, department or activation, unlock an account, or reset its password."""
    changes = body.model_dump(exclude_unset=True)
    if changes.get("role") is None:
        changes.pop("role", None)
    if changes.get("is_active") is None:
        changes.pop("is_active", None)
    user = users_service.update_user(db, actor, user_id, changes)
    return UserAdminOut(**users_service.get_out(db, user))
