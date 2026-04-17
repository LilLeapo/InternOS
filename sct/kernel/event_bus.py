"""In-process event bus. publish() persists BEFORE dispatch (zero event loss)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from .event_log import EventLog
from .events import Event

log = logging.getLogger("sct.event_bus")

Handler = Callable[[Event], Awaitable[None]]


@dataclass
class Subscription:
    pattern: str  # "domain:module:type", components may be "*"
    handler: Handler
    id: int = field(default=0)

    def matches(self, event: Event) -> bool:
        parts = self.pattern.split(":")
        if len(parts) != 3:
            return False
        dom, mod, typ = parts
        return (
            (dom == "*" or dom == event.domain)
            and (mod == "*" or mod == event.module)
            and (typ == "*" or typ == event.type)
        )


class EventBus:
    """Pub/sub over an EventLog. Subscribers run as independent asyncio tasks."""

    def __init__(self, event_log: EventLog):
        self.event_log = event_log
        self._subs: list[Subscription] = []
        self._next_id = 0
        self._tasks: set[asyncio.Task] = set()

    def subscribe(self, pattern: str, handler: Handler) -> Subscription:
        self._next_id += 1
        sub = Subscription(pattern=pattern, handler=handler, id=self._next_id)
        self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        self._subs = [s for s in self._subs if s.id != sub.id]

    async def publish(self, event: Event) -> None:
        # Persist BEFORE dispatch. If this raises, no subscriber sees the event.
        await self.event_log.append(event)
        await self._dispatch(event)

    async def _dispatch(self, event: Event) -> None:
        for sub in list(self._subs):
            if sub.matches(event):
                task = asyncio.create_task(self._safe_invoke(sub, event))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _safe_invoke(self, sub: Subscription, event: Event) -> None:
        try:
            await sub.handler(event)
        except Exception:
            log.exception(
                "subscriber %s failed on %s/%s", sub.pattern, event.domain, event.type
            )

    async def drain(self) -> None:
        """Wait for all in-flight handler tasks to complete (used in tests/demo)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
