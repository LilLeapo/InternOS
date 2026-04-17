from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

from sct.drivers.llm import make_llm_driver
from sct.drivers.llm.stub import StubDriver
from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event
from sct.kernel.process_mgr import AgentSpec, ProcessManager, ToolSpec


def test_factory_picks_stub_when_no_api_key():
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ANTHROPIC_API_KEY", None)
        assert isinstance(make_llm_driver(), StubDriver)


async def test_stub_delivery_agent_end_to_end(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        pm = ProcessManager(bus, StubDriver(), domain="hello")

        async def simulate_delivery(*, method: str, eta_days: int):
            return {"method": method, "eta_days": eta_days + 1}

        pm.register_tool(ToolSpec(name="simulate_delivery"), simulate_delivery)
        pm.register_agent(
            AgentSpec(
                name="DeliveryOptionAgent", tools=["simulate_delivery"]
            )
        )

        parent = Event(
            domain="hello", type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="s", name="s"),
        )
        await bus.publish(parent)

        out = await pm.invoke_agent(
            "DeliveryOptionAgent",
            inputs={"earliest_delivery_days": 20},
            parent=parent,
        )
        assert "ranked_options" in out
        assert len(out["ranked_options"]) == 3
        # Tool gateway should have emitted ToolCalled/ToolReturned events.
        await bus.drain()
        tool_calls = await log.query(domain="hello", type="ToolCalled")
        assert len(tool_calls) == 3
    finally:
        await log.close()


async def test_tool_gateway_blocks_unauthorized(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        pm = ProcessManager(bus, StubDriver(), domain="hello")

        async def foo():
            return 1

        pm.register_tool(ToolSpec(name="foo"), foo)
        pm.register_agent(AgentSpec(name="A", tools=[]))  # no tool access

        parent = Event(
            domain="hello", type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="s", name="s"),
        )

        # Direct gateway call should raise PermissionError.
        import pytest
        with pytest.raises(PermissionError):
            await pm._call_tool(
                agent=pm._agents["A"],
                tool_name="foo",
                kwargs={},
                parent=parent,
                module="m",
            )
    finally:
        await log.close()
