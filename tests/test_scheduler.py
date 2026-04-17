from __future__ import annotations

import asyncio
from pathlib import Path

from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.events import Actor, ActorKind, Event
from sct.kernel.module_loader import PolicyEngine
from sct.kernel.process_mgr import ProcessManager
from sct.kernel.scheduler import Scheduler, WorkflowContext
from sct.kernel.signal import SignalHub
from sct.kernel.vfs import VFS
from sct.drivers.llm.stub import StubDriver


async def test_workflow_triggers_on_pattern(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        vfs = VFS(bus)
        policy = PolicyEngine(bus, domain="d")
        pm = ProcessManager(bus, StubDriver(), domain="d")
        signals = SignalHub(bus, domain="d")
        sched = Scheduler(
            bus=bus, vfs=vfs, policy=policy, agents=pm, signals=signals, domain="d"
        )

        ran = asyncio.Event()

        async def wf(ctx: WorkflowContext) -> None:
            ran.set()

        sched.register_workflow(
            name="W", trigger_pattern="d:m:Ping", module="m", fn=wf
        )

        await bus.publish(
            Event(
                domain="d", module="m", type="Ping",
                actor=Actor(kind=ActorKind.SYSTEM, id="s", name="s"),
            )
        )
        for _ in range(3):
            await bus.drain()
            await sched.drain()
        assert ran.is_set()

        # Lifecycle events logged.
        started = await log.query(domain="d", type="WorkflowStarted")
        completed = await log.query(domain="d", type="WorkflowCompleted")
        assert started and completed
    finally:
        await log.close()
