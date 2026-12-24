from __future__ import annotations

from datetime import datetime

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.core.deps import Principal, client_ip, get_current_user
from sentinels.core.tokens import decode_access_token
from sentinels.db import get_db
from sentinels.models import User
from sentinels.schemas.api import TokenOut, UserOut
from sentinels.security.rate_limit import limiter
from sentinels.services import auth as auth_service
from sentinels.services.auth import AuthError, ClientInfo, IssuedTokens

router = APIRouter()

REFRESH_COOKIE_PATH = "/api/v1/auth"


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=256)


class LogoutIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=256)
    all_sessions: StrictBool = False


class SessionOut(BaseModel):
    id: str
    created_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool


class LogoutOut(BaseModel):
    revoked: int


def _client(request: Request) -> ClientInfo:
    return ClientInfo(ip=client_ip(request), user_agent=request.headers.get("user-agent"))


def _cookie_secure() -> bool:
    settings = get_settings()
    if settings.refresh_cookie_secure is None:
        return settings.app_env == "production"
    return settings.refresh_cookie_secure


def _set_refresh_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        get_settings().refresh_cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        get_settings().refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
    )


def _token_response(issued: IssuedTokens, response: Response) -> TokenOut:
    _set_refresh_cookie(response, issued.refresh_token, issued.refresh_expires_in)
    return TokenOut(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        refresh_token=issued.refresh_token,
        refresh_expires_in=issued.refresh_expires_in,
        user=UserOut.model_validate(issued.user),
    )


def _raise(exc: AuthError) -> HTTPException:
    return HTTPException(exc.status_code, exc.detail, headers=exc.headers or None)


def _check_login_rate(request: Request) -> None:
    allowed, retry = limiter.hit(f"login:{client_ip(request)}", get_settings().rate_limit_login_per_minute)
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts", headers={"Retry-After": str(retry)}
        )


async def _credentials(request: Request) -> tuple[str, str]:
    ctype = request.headers.get("content-type", "")
    try:
        if ctype.startswith("application/json"):
            data = LoginIn.model_validate(await request.json())
            return data.username, data.password
        form = await request.form()
        username, password = str(form.get("username") or ""), str(form.get("password") or "")
    except (ValueError, TypeError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid login payload") from exc
    if not username or not password:
        # Same response as a wrong password: no distinction between missing and incorrect credentials.
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if len(username) > 64 or len(password) > 256:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "username or password too long")
    return username, password


def _login(request: Request, response: Response, db: Session, username: str, password: str) -> TokenOut:
    _check_login_rate(request)
    try:
        issued = auth_service.authenticate(db, username, password, _client(request))
    except AuthError as exc:
        raise _raise(exc) from exc
    return _token_response(issued, response)


@router.post(
    "/login",
    response_model=TokenOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": LoginIn.model_json_schema()},
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "type": "object",
                        "properties": {"username": {"type": "string"}, "password": {"type": "string"}},
                        "required": ["username", "password"],
                    }
                },
            },
        }
    },
)
async def login(request: Request, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    """Sign in with JSON or form credentials. Sets the httpOnly refresh cookie."""
    username, password = await _credentials(request)
    return _login(request, response, db, username, password)


@router.post("/token", response_model=TokenOut)
async def token(request: Request, response: Response, db: Session = Depends(get_db)) -> TokenOut:
    """OAuth2 password flow (form). Kept for Swagger UI and existing API clients."""
    username, password = await _credentials(request)
    return _login(request, response, db, username, password)


def _refresh_token_from(request: Request, body_token: str | None) -> str | None:
    return request.cookies.get(get_settings().refresh_cookie_name) or body_token


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    body: RefreshIn | None = None,
    db: Session = Depends(get_db),
) -> TokenOut:
    """Rotate the refresh token (cookie or JSON body) and issue a new access token."""
    allowed, retry = limiter.hit(
        f"refresh:{client_ip(request)}", get_settings().rate_limit_login_per_minute * 3
    )
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many refresh attempts",
            headers={"Retry-After": str(retry)},
        )
    raw = _refresh_token_from(request, body.refresh_token if body else None)
    if not raw:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Missing refresh token", headers={"WWW-Authenticate": "Bearer"}
        )
    try:
        issued = auth_service.rotate(db, raw, _client(request))
    except AuthError as exc:
        _clear_refresh_cookie(response)
        err = _raise(exc)
        err.headers = {**(err.headers or {}), "Set-Cookie": response.headers.get("set-cookie", "")}
        raise err from exc
    return _token_response(issued, response)


def _optional_user(token: str | None, db: Session) -> User | None:
    if not token:
        return None
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        return None
    return db.query(User).filter(User.username == claims["sub"]).one_or_none()


@router.post("/logout", response_model=LogoutOut)
def logout(
    request: Request,
    response: Response,
    body: LogoutIn | None = None,
    db: Session = Depends(get_db),
) -> LogoutOut:
    """Revoke the current refresh token (or all sessions with `all_sessions: true`)."""
    body = body or LogoutIn()
    raw = _refresh_token_from(request, body.refresh_token)
    # Optional bearer token, read manually so the contract does not mark logout as requiring auth.
    header = request.headers.get("authorization", "")
    scheme, _, credentials = header.partition(" ")
    actor = _optional_user(credentials.strip() if scheme.lower() == "bearer" else None, db)
    if body.all_sessions and actor is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Authentication required to sign out all sessions",
            headers={"WWW-Authenticate": "Bearer"},
        )
    revoked = auth_service.logout(db, raw, actor, body.all_sessions, _client(request))
    _clear_refresh_cookie(response)
    return LogoutOut(revoked=revoked)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SessionOut]:
    current = auth_service.find_session(db, request.cookies.get(get_settings().refresh_cookie_name))
    return [
        SessionOut(
            id=row.id,
            created_at=row.created_at,
            expires_at=row.expires_at,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
            current=current is not None and current.family_id == row.family_id,
        )
        for row in auth_service.active_sessions(db, principal.id)
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: str,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    user = db.get(User, principal.id)
    if user is None or not auth_service.revoke_session(db, user, session_id, _client(request)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut)
def me(user: Principal = Depends(get_current_user)) -> UserOut:
    return UserOut(
        username=user.username, full_name=user.full_name, role=user.role, department_id=user.department_id
    )
