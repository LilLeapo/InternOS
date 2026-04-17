from __future__ import annotations

from pathlib import Path

from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event
from sct.kernel.module_loader import PolicyEngine


async def test_policy_versioning_and_rollback(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        engine = PolicyEngine(bus, domain="d")
        engine.register("pick", "1.0", lambda ctx: {"v": 1})
        engine.register("pick", "2.0", lambda ctx: {"v": 2})

        parent = Event(
            domain="d", type="Seed",
            actor=Actor(kind=ActorKind.SYSTEM, id="s", name="s"),
        )
        await bus.publish(parent)

        latest = await engine.evaluate("pick", {}, parent=parent)
        assert latest.value == {"v": 2}
        assert latest.policy_version == "2.0"

        engine.rollback("pick", "1.0")
        rolled = await engine.evaluate("pick", {}, parent=parent)
        assert rolled.value == {"v": 1}
    finally:
        await log.close()
