from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class LLMError(RuntimeError):
    """Raised when a provider cannot produce a completion."""


@dataclass(frozen=True)
class LLMRequest:
    department_id: str
    system_prompt: str
    user_prompt: str
    # Structured context so deterministic providers do not need to parse prompts.
    context: dict[str, object]


class LLMProvider(Protocol):
    name: str

    def complete(self, request: LLMRequest) -> str: ...
