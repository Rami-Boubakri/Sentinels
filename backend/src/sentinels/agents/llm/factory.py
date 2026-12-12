from __future__ import annotations

from sentinels.agents.llm.base import LLMProvider
from sentinels.agents.llm.groq import GroqProvider
from sentinels.agents.llm.mock import MockProvider
from sentinels.config import get_settings


def get_provider() -> LLMProvider:
    if get_settings().resolved_llm_provider == "groq":
        return GroqProvider.from_settings()
    return MockProvider()
