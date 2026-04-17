"""DeliveryOptionAgent spec + tools for the hello domain."""

from __future__ import annotations

from typing import Any

from ...kernel.process_mgr import AgentSpec, ProcessManager, ToolSpec


def register(pm: ProcessManager) -> None:
    # ----- Tools -----
    async def simulate_delivery(*, method: str, eta_days: int) -> dict[str, Any]:
        # Fake "physics": a tiny deterministic adjustment.
        adjusted = eta_days + {"air": 0, "express_sea": 1, "standard_sea": 2}.get(
            method, 0
        )
        return {"method": method, "eta_days": adjusted}

    async def get_logistics_options(
        *, origin: str = "cn", dest: str = "us"
    ) -> dict[str, Any]:
        return {"routes": ["air", "express_sea", "standard_sea"]}

    pm.register_tool(
        ToolSpec(name="simulate_delivery", description="Simulate an ETA for a method"),
        simulate_delivery,
    )
    pm.register_tool(
        ToolSpec(name="get_logistics_options", description="Available logistics methods"),
        get_logistics_options,
    )

    # ----- Agent -----
    pm.register_agent(
        AgentSpec(
            name="DeliveryOptionAgent",
            version="1.0",
            purpose="Generate ranked delivery plans with justifications",
            system_prompt=(
                "You are DeliveryOptionAgent. You receive pre-computed supply/"
                "capacity/logistics data for one order and must produce 3-5 ranked "
                "delivery options. Do not perform numerical computation beyond "
                "sorting and combining."
            ),
            tools=["simulate_delivery", "get_logistics_options"],
        )
    )
