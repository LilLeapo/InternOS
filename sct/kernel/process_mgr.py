"""Process Manager — agent runtime + tool gateway (PRD §3.5)."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, TYPE_CHECKING

from pydantic import BaseModel, Field

from .event_bus import EventBus
from .events import Actor, ActorKind, Event, new_event

if TYPE_CHECKING:
    from ..drivers.llm.base import LLMDriver


class ToolSpec(BaseModel):
    name: str
    description: str = ""
    side_effects: bool = False  # side-effectful tools must go via Signal, not direct call


class AgentSpec(BaseModel):
    name: str
    version: str = "1.0"
    model: str = "claude-sonnet-4-6"
    purpose: str = ""
    system_prompt: str = ""
    tools: list[str] = Field(default_factory=list)
    max_iterations: int = 5
    max_tokens: int = 8000
    timeout_seconds: int = 60


class ProcessManager:
    """Lifecycle + invocation gateway for stateless agents."""

    def __init__(self, bus: EventBus, llm: "LLMDriver", domain: str):
        self._bus = bus
        self._llm = llm
        self._domain = domain
        self._agents: dict[str, AgentSpec] = {}
        self._tools: dict[str, tuple[ToolSpec, Callable[..., Awaitable[Any]]]] = {}
        self._semaphores: dict[str, asyncio.Semaphore] = {}

    # ---- registration ----------------------------------------------------

    def register_agent(self, spec: AgentSpec, *, max_concurrent: int = 4) -> None:
        self._agents[spec.name] = spec
        self._semaphores[spec.name] = asyncio.Semaphore(max_concurrent)

    def register_tool(
        self, spec: ToolSpec, fn: Callable[..., Awaitable[Any]]
    ) -> None:
        self._tools[spec.name] = (spec, fn)

    def list_tools(self) -> list[str]:
        return sorted(self._tools)

    # ---- invocation ------------------------------------------------------

    async def invoke_agent(
        self, name: str, inputs: dict[str, Any], *, parent: Event, module: str = ""
    ) -> dict[str, Any]:
        spec = self._agents.get(name)
        if spec is None:
            raise KeyError(f"Unknown agent: {name}")
        sem = self._semaphores[name]

        async with sem:
            # Emit AgentInvoked
            invoke_event = new_event(
                domain=self._domain,
                module=module,
                type="AgentInvoked",
                actor=Actor(
                    kind=ActorKind.AGENT, id=spec.name, name=f"{spec.name}@{spec.version}"
                ),
                payload={"agent": spec.name, "version": spec.version, "inputs": inputs},
                parent=parent,
            )
            await self._bus.publish(invoke_event)

            # Build a tool-callable proxy the LLM driver can invoke.
            async def call_tool(tool_name: str, **kwargs: Any) -> Any:
                return await self._call_tool(
                    agent=spec, tool_name=tool_name, kwargs=kwargs,
                    parent=invoke_event, module=module,
                )

            tool_specs = [self._tools[t][0] for t in spec.tools if t in self._tools]
            try:
                output = await asyncio.wait_for(
                    self._llm.invoke(
                        spec=spec, inputs=inputs, tools=tool_specs, call_tool=call_tool
                    ),
                    timeout=spec.timeout_seconds,
                )
            except asyncio.TimeoutError:
                await self._bus.publish(
                    new_event(
                        domain=self._domain,
                        module=module,
                        type="AgentTimedOut",
                        actor=Actor(kind=ActorKind.AGENT, id=spec.name, name=spec.name),
                        payload={"agent": spec.name},
                        parent=invoke_event,
                    )
                )
                raise

            await self._bus.publish(
                new_event(
                    domain=self._domain,
                    module=module,
                    type="AgentCompleted",
                    actor=Actor(
                        kind=ActorKind.AGENT, id=spec.name, name=spec.name
                    ),
                    payload={"agent": spec.name, "output": output},
                    parent=invoke_event,
                )
            )
            return output

    async def _call_tool(
        self,
        *,
        agent: AgentSpec,
        tool_name: str,
        kwargs: dict[str, Any],
        parent: Event,
        module: str,
    ) -> Any:
        if tool_name not in agent.tools:
            raise PermissionError(
                f"Agent {agent.name} is not authorized for tool {tool_name}"
            )
        if tool_name not in self._tools:
            raise KeyError(f"Unknown tool: {tool_name}")
        spec, fn = self._tools[tool_name]
        call_event = new_event(
            domain=self._domain,
            module=module,
            type="ToolCalled",
            actor=Actor(kind=ActorKind.AGENT, id=agent.name, name=agent.name),
            payload={"tool": tool_name, "args": kwargs},
            parent=parent,
        )
        await self._bus.publish(call_event)
        result = await fn(**kwargs)
        await self._bus.publish(
            new_event(
                domain=self._domain,
                module=module,
                type="ToolReturned",
                actor=Actor(kind=ActorKind.AGENT, id=agent.name, name=agent.name),
                payload={"tool": tool_name, "result": result},
                parent=call_event,
            )
        )
        return result
