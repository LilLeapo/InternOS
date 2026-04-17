"""Scheduler — event-triggered workflows with suspend/resume support (PRD §3.1)."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .event_bus import EventBus
from .events import Actor, ActorKind, Event, new_event
from .module_loader import PolicyEngine
from .process_mgr import ProcessManager
from .signal import SignalHub
from .vfs import VFS


@dataclass
class WorkflowContext:
    """Everything a workflow needs, assembled per-invocation."""
    workflow_id: str
    workflow_name: str
    trigger_event: Event
    domain: str
    module: str
    vfs: VFS
    policy: PolicyEngine
    agents: ProcessManager
    signals: SignalHub
    bus: EventBus


@dataclass
class WorkflowSpec:
    name: str
    trigger_pattern: str
    module: str
    fn: Callable[[WorkflowContext], Awaitable[Any]]
    instances: set[str] = field(default_factory=set)


class Scheduler:
    def __init__(
        self,
        *,
        bus: EventBus,
        vfs: VFS,
        policy: PolicyEngine,
        agents: ProcessManager,
        signals: SignalHub,
        domain: str,
    ):
        self._bus = bus
        self._vfs = vfs
        self._policy = policy
        self._agents = agents
        self._signals = signals
        self._domain = domain
        self._workflows: dict[str, WorkflowSpec] = {}
        self._running: dict[str, asyncio.Task] = {}

    def register_workflow(
        self,
        *,
        name: str,
        trigger_pattern: str,
        module: str,
        fn: Callable[[WorkflowContext], Awaitable[Any]],
    ) -> None:
        spec = WorkflowSpec(
            name=name, trigger_pattern=trigger_pattern, module=module, fn=fn
        )
        self._workflows[name] = spec

        async def handler(event: Event) -> None:
            await self._start(spec, event)

        self._bus.subscribe(trigger_pattern, handler)

    async def _start(self, spec: WorkflowSpec, trigger: Event) -> None:
        workflow_id = str(uuid.uuid4())
        spec.instances.add(workflow_id)

        start_event = new_event(
            domain=self._domain,
            module=spec.module,
            type="WorkflowStarted",
            actor=Actor(
                kind=ActorKind.SYSTEM, id="scheduler", name="Scheduler"
            ),
            payload={"workflow_id": workflow_id, "workflow": spec.name},
            parent=trigger,
        )
        await self._bus.publish(start_event)

        ctx = WorkflowContext(
            workflow_id=workflow_id,
            workflow_name=spec.name,
            trigger_event=trigger,
            domain=self._domain,
            module=spec.module,
            vfs=self._vfs,
            policy=self._policy,
            agents=self._agents,
            signals=self._signals,
            bus=self._bus,
        )

        async def run() -> None:
            try:
                await spec.fn(ctx)
                await self._bus.publish(
                    new_event(
                        domain=self._domain,
                        module=spec.module,
                        type="WorkflowCompleted",
                        actor=Actor(
                            kind=ActorKind.SYSTEM, id="scheduler", name="Scheduler"
                        ),
                        payload={"workflow_id": workflow_id, "workflow": spec.name},
                        parent=start_event,
                    )
                )
            except Exception as e:
                await self._bus.publish(
                    new_event(
                        domain=self._domain,
                        module=spec.module,
                        type="WorkflowFailed",
                        actor=Actor(
                            kind=ActorKind.SYSTEM, id="scheduler", name="Scheduler"
                        ),
                        payload={
                            "workflow_id": workflow_id,
                            "workflow": spec.name,
                            "error": str(e),
                        },
                        parent=start_event,
                    )
                )
                raise
            finally:
                spec.instances.discard(workflow_id)
                self._running.pop(workflow_id, None)

        task = asyncio.create_task(run())
        self._running[workflow_id] = task

    async def drain(self) -> None:
        """Await all currently-running workflow tasks (used in demos/tests)."""
        while self._running:
            await asyncio.gather(
                *list(self._running.values()), return_exceptions=True
            )

    def list_workflows(self) -> list[str]:
        return sorted(self._workflows)
