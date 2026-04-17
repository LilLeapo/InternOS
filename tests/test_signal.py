from __future__ import annotations

import asyncio
from pathlib import Path

from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event
from sct.kernel.signal import SignalHub


async def test_signal_suspend_then_resume(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        hub = SignalHub(bus, domain="d")
        parent = Event(
            domain="d",
            module="m",
            type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="sys", name="sys"),
        )
        await bus.publish(parent)

        # Raise the signal first — returns the future the "workflow" would await.
        sid, fut = await hub.raise_signal(
            signal_type="approval",
            data={"order_id": "X"},
            parent=parent,
        )
        assert sid in hub.list_pending()

        # Wrap the future in a coroutine so we can schedule it as a task.
        async def wait_for_response():
            return await fut

        task = asyncio.create_task(wait_for_response())
        await asyncio.sleep(0)
        assert not task.done()

        await hub.respond_signal(
            signal_id=sid,
            response={"decision": "approve"},
            responder=Actor(kind=ActorKind.HUMAN, id="u1", name="Alice"),
            parent=parent,
        )
        result = await asyncio.wait_for(task, timeout=1.0)
        assert result == {"decision": "approve"}
        assert not hub.list_pending()
    finally:
        await log.close()
