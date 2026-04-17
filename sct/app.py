"""App wiring — boot the kernel, mount drivers, register the hello domain."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .domains.hello import agents as hello_agents
from .domains.hello import events as hello_events
from .domains.hello import policies as hello_policies
from .domains.hello import projections as hello_projections
from .domains.hello import workflow as hello_workflow
from .drivers.llm import make_llm_driver
from .kernel.event_bus import EventBus
from .kernel.event_log import EventLog
from .kernel.events import Actor, ActorKind, Event, new_event
from .kernel.metrics import MetricsCollector, attach_metrics
from .kernel.module_loader import PolicyEngine
from .kernel.process_mgr import ProcessManager
from .kernel.scheduler import Scheduler
from .kernel.signal import SignalHub
from .kernel.snapshots import SnapshotStore
from .kernel.syslog import Syslog
from .kernel.vfs import VFS, MemoryProjection


@dataclass
class App:
    event_log: EventLog
    bus: EventBus
    vfs: VFS
    policy: PolicyEngine
    agents: ProcessManager
    signals: SignalHub
    scheduler: Scheduler
    syslog: Syslog
    metrics: MetricsCollector
    snapshots: SnapshotStore
    inventory: MemoryProjection  # exposed so demo/tests can seed data

    async def settle(self, rounds: int = 4) -> None:
        """Wait for all in-flight bus handlers and workflows to complete."""
        for _ in range(rounds):
            await self.bus.drain()
            await self.scheduler.drain()

    async def snapshot(self) -> None:
        await self.snapshots.save("inventory", self.inventory)

    async def close(self) -> None:
        await self.settle()
        await self.event_log.close()


async def boot(
    *,
    data_dir: str | Path | None = None,
    domain: str = "hello",
    replay: bool = True,
) -> App:
    """Boot the kernel.

    If ``replay`` is True (default), on startup we:
      1. Load any snapshot files into projections.
      2. Replay the event log to bring projections up to date.
      3. Re-arm any ``SignalRaised`` events that never got a response.

    Workflows that were mid-execution when the process died are **not**
    resumed in Phase 0 — their scheduler-side Python state is lost. A true
    resume would require workflow code to be a persisted state machine
    (PRD §3.1 deferred).
    """
    data_dir = Path(data_dir or os.environ.get("SCT_DATA_DIR", "./data"))
    db_path = data_dir / "events" / f"{domain}.db"
    snap_dir = data_dir / "snapshots" / domain

    event_log = EventLog(db_path)
    await event_log.open()

    bus = EventBus(event_log)
    vfs = VFS(bus)
    inventory = MemoryProjection()
    vfs.mount("/inventory", inventory)

    # Live updates: projection subscribes to InventoryChanged.
    hello_projections.attach_inventory(bus, inventory)

    policy = PolicyEngine(bus, domain=domain)
    hello_policies.register(policy)

    agents = ProcessManager(bus, make_llm_driver(), domain=domain)
    hello_agents.register(agents)

    signals = SignalHub(bus, domain=domain)

    scheduler = Scheduler(
        bus=bus, vfs=vfs, policy=policy, agents=agents, signals=signals, domain=domain
    )
    hello_workflow.register(scheduler)

    metrics = MetricsCollector()
    attach_metrics(bus, metrics)
    syslog = Syslog(event_log, metrics=metrics)

    snapshots = SnapshotStore(snap_dir)

    if replay:
        # 1. Snapshot → projection.
        await snapshots.load("inventory", inventory)
        # 2. Replay events since snapshot (Phase 0 replays everything; snapshot
        #    positioning is PRD §3.3 future work).
        await event_log.replay(hello_projections.applier(inventory))
        # 3. Re-arm unresolved signals.
        await _rearm_signals(event_log, signals)

    return App(
        event_log=event_log,
        bus=bus,
        vfs=vfs,
        policy=policy,
        agents=agents,
        signals=signals,
        scheduler=scheduler,
        syslog=syslog,
        metrics=metrics,
        snapshots=snapshots,
        inventory=inventory,
    )


async def _rearm_signals(event_log: EventLog, signals: SignalHub) -> None:
    raised = await event_log.query(type="SignalRaised", limit=10_000)
    responded = {
        e.payload.get("signal_id")
        for e in await event_log.query(type="SignalResponded", limit=10_000)
    }
    for ev in raised:
        sid = ev.payload.get("signal_id")
        if sid and sid not in responded:
            signals.rearm(signal_id=sid)


# ---- Convenience helpers (used by scripts/tests) ----------------------------


async def seed_inventory(app: App, sku: str, qty: int) -> None:
    """Seed inventory via an event so it's captured in the log and replayable."""
    await app.bus.publish(
        new_event(
            domain=hello_events.DOMAIN,
            module=hello_events.INVENTORY_MODULE,
            type=hello_events.INVENTORY_CHANGED,
            actor=Actor(kind=ActorKind.EXTERNAL, id="seed", name="seed"),
            payload={"sku": sku, "on_hand": qty},
        )
    )
    # Immediately settle so the projection handler runs.
    await app.bus.drain()


hello_events = hello_events  # re-export for demos
