from __future__ import annotations

import asyncio
from pathlib import Path

from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event


async def _bus(tmp_path: Path) -> tuple[EventLog, EventBus]:
    log = EventLog(tmp_path / "events.db")
    await log.open()
    return log, EventBus(log)


async def test_publish_dispatches_to_matching_subscribers(tmp_path: Path):
    log, bus = await _bus(tmp_path)
    try:
        received: list[Event] = []

        async def handler(ev: Event) -> None:
            received.append(ev)

        bus.subscribe("d:m:Foo", handler)
        bus.subscribe("d:*:*", handler)  # catch-all under domain d
        actor = Actor(kind=ActorKind.SYSTEM, id="s", name="s")
        await bus.publish(Event(domain="d", module="m", type="Foo", actor=actor))
        await bus.drain()
        assert len(received) == 2
    finally:
        await log.close()


async def test_publish_persists_before_dispatch(tmp_path: Path):
    log, bus = await _bus(tmp_path)
    try:
        async def failing(ev: Event) -> None:
            raise RuntimeError("boom")

        bus.subscribe("*:*:*", failing)
        await bus.publish(
            Event(
                domain="d",
                type="T",
                actor=Actor(kind=ActorKind.SYSTEM, id="s", name="s"),
            )
        )
        await bus.drain()
        # Event is persisted even though the subscriber blew up.
        assert await log.count() == 1
    finally:
        await log.close()
