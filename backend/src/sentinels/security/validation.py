"""Strict schema validation for inbound events (allowlists, lengths, structure limits)."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sentinels.domain import EventType

_METADATA_KEY = re.compile(r"^[A-Za-z0-9_]{1,40}$")
_FORBIDDEN_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MAX_METADATA_DEPTH = 3
MAX_METADATA_ITEMS = 30
MAX_METADATA_STRING = 1000


def _check_metadata(value: Any, depth: int, counter: list[int]) -> None:
    if depth > MAX_METADATA_DEPTH:
        raise ValueError(f"metadata nesting deeper than {MAX_METADATA_DEPTH}")
    if isinstance(value, dict):
        for key, item in value.items():
            counter[0] += 1
            if not isinstance(key, str) or not _METADATA_KEY.match(key):
                raise ValueError("metadata keys must match ^[A-Za-z0-9_]{1,40}$")
            _check_metadata(item, depth + 1, counter)
    elif isinstance(value, list):
        for item in value:
            counter[0] += 1
            _check_metadata(item, depth + 1, counter)
    elif isinstance(value, str):
        if len(value) > MAX_METADATA_STRING:
            raise ValueError(f"metadata strings are limited to {MAX_METADATA_STRING} characters")
    elif value is not None and not isinstance(value, bool | int | float):
        raise ValueError("unsupported metadata value type")
    if counter[0] > MAX_METADATA_ITEMS:
        raise ValueError(f"metadata limited to {MAX_METADATA_ITEMS} items")


class EventSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: Literal["dashboard", "api", "core_banking", "demo"] = "api"
    customer_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{2,31}$")
    event_type: EventType
    details: str = Field(min_length=20, max_length=8000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("details")
    @classmethod
    def _no_control_chars(cls, value: str) -> str:
        if _FORBIDDEN_CHARS.search(value):
            raise ValueError("details contains forbidden control characters")
        return value

    @field_validator("metadata")
    @classmethod
    def _metadata_limits(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_metadata(value, 1, [0])
        return value
