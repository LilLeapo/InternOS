from __future__ import annotations

from pathlib import Path

import pytest

from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event, new_event


async def _log(tmp_path: Path) -> EventLog:
    log = EventLog(tmp_path / "events.db")
    await log.open()
    return log


async def test_append_and_by_trace(tmp_path: Path):
    log = await _log(tmp_path)
    try:
        actor = Actor(kind=ActorKind.SYSTEM, id="sys", name="sys")
        root = Event(domain="d", type="Root", actor=actor)
        child = new_event(domain="d", type="Child", actor=actor, parent=root)
        await log.append(root)
        await log.append(child)
        events = await log.by_trace(root.trace_id)
        assert [e.type for e in events] == ["Root", "Child"]
        assert events[1].parent_event_id == root.event_id
    finally:
        await log.close()


async def test_query_filters(tmp_path: Path):
    log = await _log(tmp_path)
    try:
        actor = Actor(kind=ActorKind.SYSTEM, id="sys", name="sys")
        for typ in ["A", "B", "A"]:
            await log.append(Event(domain="d", type=typ, actor=actor))
        events_a = await log.query(domain="d", type="A")
        assert len(events_a) == 2
        assert await log.count() == 3
    finally:
        await log.close()


async def test_persistence_across_reopen(tmp_path: Path):
    db = tmp_path / "events.db"
    log = EventLog(db)
    await log.open()
    actor = Actor(kind=ActorKind.SYSTEM, id="sys", name="sys")
    await log.append(Event(domain="d", type="T", actor=actor))
    await log.close()

    log2 = EventLog(db)
    await log2.open()
    try:
        assert await log2.count() == 1
        # New append must continue the sequence.
        await log2.append(Event(domain="d", type="T2", actor=actor))
        assert await log2.count() == 2
    finally:
        await log2.close()
