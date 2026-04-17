from __future__ import annotations

from pathlib import Path

from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event, new_event
from sct.kernel.syslog import Syslog


async def test_trace_tree_reconstruction(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        actor = Actor(kind=ActorKind.SYSTEM, id="s", name="s")
        root = Event(domain="d", type="Root", actor=actor)
        c1 = new_event(domain="d", type="C1", actor=actor, parent=root)
        c2 = new_event(domain="d", type="C2", actor=actor, parent=root)
        gc = new_event(domain="d", type="GC", actor=actor, parent=c1)
        for ev in (root, c1, c2, gc):
            await log.append(ev)

        syslog = Syslog(log)
        tree = await syslog.trace_tree(root.trace_id)
        assert len(tree) == 1
        r = tree[0]
        assert r.event.type == "Root"
        types = {c.event.type for c in r.children}
        assert types == {"C1", "C2"}
        c1_node = next(c for c in r.children if c.event.type == "C1")
        assert len(c1_node.children) == 1
        assert c1_node.children[0].event.type == "GC"

        explained = await syslog.explain(root.trace_id)
        assert "Root" in explained and "GC" in explained
    finally:
        await log.close()
