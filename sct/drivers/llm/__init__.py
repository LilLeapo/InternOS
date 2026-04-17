"""LLM driver package — picks stub vs real based on environment."""

from __future__ import annotations

import os

from .base import LLMDriver
from .stub import StubDriver


def make_llm_driver() -> LLMDriver:
    """Return the real Anthropic driver if ANTHROPIC_API_KEY is set and the SDK
    is installed; otherwise fall back to the deterministic stub."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            from .anthropic import AnthropicDriver
            return AnthropicDriver()
        except Exception:
            # SDK missing or init failure → fall back silently to stub.
            pass
    return StubDriver()


__all__ = ["LLMDriver", "StubDriver", "make_llm_driver"]
