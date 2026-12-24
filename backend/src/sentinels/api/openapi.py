"""OpenAPI post-processing: document the error responses every route can return.

FastAPI documents only success and request-validation (422) responses by default. Clients and
contract tests then see 401/403/404/409/423/429 as undocumented. This adds the shared error
responses, without overriding responses a route declares itself.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

_ERROR_SCHEMA = {
    "type": "object",
    "properties": {"detail": {"description": "Human-readable error message or validation errors"}},
}

_COMMON: dict[str, str] = {
    "401": "Missing, invalid or expired credentials",
    "403": "Authenticated but not allowed (role, department scope or security block)",
    "404": "Resource not found or not visible to the caller",
    "409": "Conflict with the current state of the resource",
    "429": "Rate limit exceeded (see Retry-After header)",
}

_AUTH_EXTRA: dict[str, dict[str, str]] = {
    "/api/v1/auth/login": {
        "422": "Invalid login payload",
        "423": "Account temporarily locked (see Retry-After header)",
    },
    "/api/v1/auth/token": {
        "422": "Invalid login payload",
        "423": "Account temporarily locked (see Retry-After header)",
    },
}

_PUBLIC = {
    "/health",
    "/api/v1/auth/login",
    "/api/v1/auth/token",
    "/api/v1/auth/refresh",
    "/api/v1/auth/logout",
}

_METHODS = {"get", "post", "patch", "put", "delete"}


def _response(description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": _ERROR_SCHEMA}}}


def build_openapi(app: FastAPI) -> dict[str, Any]:
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    for path, operations in schema.get("paths", {}).items():
        for method, operation in operations.items():
            if method not in _METHODS:
                continue
            responses = operation.setdefault("responses", {})
            extra = dict(_AUTH_EXTRA.get(path, {}))
            if path not in _PUBLIC:
                extra.update(_COMMON)
            elif path != "/health":
                extra.update({k: v for k, v in _COMMON.items() if k in {"401", "429"}})
            if "requestBody" in operation or method in {"post", "patch", "put"}:
                extra.setdefault("400", "Malformed request body")
            for code, description in extra.items():
                responses.setdefault(code, _response(description))
            if path == "/api/v1/stream/events":
                responses.setdefault("200", {"description": "Server-sent event stream"})
                responses["200"]["content"] = {"text/event-stream": {"schema": {"type": "string"}}}
                responses["200"].get("content", {}).pop("application/json", None)
    app.openapi_schema = schema
    return schema
