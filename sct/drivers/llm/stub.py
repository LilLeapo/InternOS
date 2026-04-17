"""Deterministic stub LLM driver. Handy for tests and for running without API keys."""

from __future__ import annotations

from typing import Any

from ...kernel.process_mgr import AgentSpec, ToolSpec
from .base import LLMDriver, ToolCaller


class StubDriver(LLMDriver):
    """Returns canned structured output keyed by agent name.

    Also exercises the tool gateway so trace chains look realistic. For the
    DeliveryOptionAgent, the stub calls `simulate_delivery` once per option
    then returns 3 ranked options.
    """

    async def invoke(
        self,
        *,
        spec: AgentSpec,
        inputs: dict[str, Any],
        tools: list[ToolSpec],
        call_tool: ToolCaller,
    ) -> dict[str, Any]:
        handler = _HANDLERS.get(spec.name)
        if handler is None:
            return {"stub": True, "agent": spec.name, "inputs": inputs}
        return await handler(inputs=inputs, tools=tools, call_tool=call_tool)


async def _delivery_options(
    *, inputs: dict[str, Any], tools: list[ToolSpec], call_tool: ToolCaller
) -> dict[str, Any]:
    baseline_days = int(inputs.get("earliest_delivery_days", 30))
    tool_names = {t.name for t in tools}

    options: list[dict[str, Any]] = []
    candidates = [
        ("air", -14, 3.2, "green"),
        ("express_sea", -7, 1.8, "yellow"),
        ("standard_sea", 0, 1.0, "green"),
    ]
    for method, day_delta, cost_mult, risk in candidates:
        eta_days = max(1, baseline_days + day_delta)
        if "simulate_delivery" in tool_names:
            sim = await call_tool(
                "simulate_delivery", method=method, eta_days=eta_days
            )
            eta_days = int(sim.get("eta_days", eta_days))
        options.append(
            {
                "method": method,
                "eta_days": eta_days,
                "cost_multiplier": cost_mult,
                "risk": risk,
                "reason": f"{method}: trades cost for speed",
            }
        )

    options.sort(key=lambda o: (o["eta_days"], o["cost_multiplier"]))
    return {"ranked_options": options}


_HANDLERS = {
    "DeliveryOptionAgent": _delivery_options,
}
