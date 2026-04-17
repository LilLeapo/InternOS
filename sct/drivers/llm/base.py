"""LLM driver interface. Implementations: stub, anthropic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from ...kernel.process_mgr import AgentSpec, ToolSpec

ToolCaller = Callable[..., Awaitable[Any]]


class LLMDriver(ABC):
    """Unified surface for agent invocation. Implementations translate to SDK calls."""

    @abstractmethod
    async def invoke(
        self,
        *,
        spec: "AgentSpec",
        inputs: dict[str, Any],
        tools: list["ToolSpec"],
        call_tool: ToolCaller,
    ) -> dict[str, Any]:
        """Run the agent and return its structured output."""
