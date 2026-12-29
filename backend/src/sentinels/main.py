"""FastAPI application factory."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sentinels import __version__
from sentinels.api.openapi import build_openapi
from sentinels.api.v1 import (
    audit,
    auth,
    customers,
    dashboards,
    events,
    reports,
    security,
    stream,
    tickets,
    users,
)
from sentinels.config import INSECURE_DEFAULT_SECRET, get_settings
from sentinels.logging import configure_logging, get_logger, request_id_var
from sentinels.orchestrator import pipeline

log = get_logger("sentinels.http")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    log.info(
        "starting",
        extra={
            "env": settings.app_env,
            "llm_provider": settings.resolved_llm_provider,
            "llm_model": settings.resolved_llm_model,
        },
    )
    if settings.app_env != "production" and settings.secret_key == INSECURE_DEFAULT_SECRET:
        log.warning(
            "insecure development SECRET_KEY in use; set a random SECRET_KEY outside local development"
        )
    yield
    pipeline.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    app = FastAPI(
        title=settings.project_name,
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.app_env == "production" else "/docs",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
    )

    @app.middleware("http")
    async def reject_nul_bytes(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # PostgreSQL text cannot store NUL; reject it early instead of failing with a 500.
        raw_path = request.scope.get("raw_path", b"") or b""
        if b"%00" in raw_path.lower() or b"%00" in request.scope.get("query_string", b"").lower():
            return JSONResponse(
                status_code=422,
                content={
                    "detail": [
                        {
                            "type": "value_error",
                            "loc": ["query"],
                            "msg": "NUL characters are not allowed in the URL",
                        }
                    ]
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if incoming.isalnum() and len(incoming) <= 64 else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if request.url.path != "/health":
            request_id_var.set(rid)
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
            request_id_var.set("-")
        return response

    @app.get("/health", tags=["Health"])
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "version": __version__,
            "llm_provider": settings.resolved_llm_provider,
            "llm_model": settings.resolved_llm_model,
        }

    prefix = "/api/v1"
    app.include_router(auth.router, prefix=f"{prefix}/auth", tags=["Auth"])
    app.include_router(events.router, prefix=f"{prefix}/events", tags=["Events"])
    app.include_router(tickets.router, prefix=f"{prefix}/tickets", tags=["Tickets"])
    app.include_router(reports.router, prefix=f"{prefix}/reports", tags=["Reports"])
    app.include_router(dashboards.router, prefix=f"{prefix}/dashboards", tags=["Dashboards"])
    app.include_router(stream.router, prefix=f"{prefix}/stream", tags=["Stream"])
    app.include_router(customers.router, prefix=f"{prefix}/customers", tags=["Customers"])
    app.include_router(audit.router, prefix=f"{prefix}/audit", tags=["Audit"])
    app.include_router(users.router, prefix=f"{prefix}/users", tags=["Users"])
    app.include_router(security.router, prefix=f"{prefix}/security", tags=["Security"])

    def openapi() -> dict[str, Any]:
        return build_openapi(app)

    app.openapi = openapi  # type: ignore[method-assign]
    return app


app = create_app()
