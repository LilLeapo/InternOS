"""Signal — suspend/resume workflows for external (usually human) input (PRD §3.4)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from .event_bus import EventBus
from .events import Actor, ActorKind, Event, new_event


class SignalHub:
    """Tracks pending signals; signals are themselves events in the log."""

    def __init__(self, bus: EventBus, domain: str):
        self._bus = bus
        self._domain = domain
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}

    async def raise_signal(
        self,
        *,
        signal_type: str,
        data: dict[str, Any],
        parent: Event,
    ) -> tuple[str, asyncio.Future[dict[str, Any]]]:
        """Publish a SignalRaised event and return a future that will resolve on response."""
        signal_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[signal_id] = fut
        await self._bus.publish(
            new_event(
                domain=self._domain,
                module=parent.module,
                type="SignalRaised",
                actor=Actor(kind=ActorKind.SYSTEM, id="signal_hub", name="SignalHub"),
                payload={
                    "signal_id": signal_id,
                    "signal_type": signal_type,
                    "data": data,
                },
                parent=parent,
            )
        )
        return signal_id, fut

    async def respond_signal(
        self,
        *,
        signal_id: str,
        response: dict[str, Any],
        responder: Actor,
        parent: Event,
    ) -> None:
        """Resolve the awaiting future and log a SignalResponded event."""
        await self._bus.publish(
            new_event(
                domain=self._domain,
                module=parent.module,
                type="SignalResponded",
                actor=responder,
                payload={"signal_id": signal_id, "response": response},
                parent=parent,
            )
        )
        fut = self._pending.pop(signal_id, None)
        if fut and not fut.done():
            fut.set_result(response)

    def list_pending(self) -> list[str]:
        return [sid for sid, fut in self._pending.items() if not fut.done()]

    def rearm(self, *, signal_id: str) -> asyncio.Future[dict[str, Any]]:
        """Re-create a pending future for a signal that was raised in a
        previous process lifetime but not yet responded to.

        Callers (typically ``boot()``) use this to restore the ability to
        accept a human response after a restart. The returned future will be
        resolved when ``respond_signal`` is called for the same id.
        """
        if signal_id in self._pending and not self._pending[signal_id].done():
            return self._pending[signal_id]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[signal_id] = fut
        return fut
