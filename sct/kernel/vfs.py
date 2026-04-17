"""VFS — unified state read/write over event-sourced projections (PRD §3.3)."""

from __future__ import annotations

import asyncio
import fnmatch
from typing import Any, Awaitable, Callable, Protocol

from .event_bus import EventBus
from .events import Event


class Driver(Protocol):
    async def read(self, path: str) -> Any: ...
    async def query(self, pattern: str, filters: dict[str, Any] | None) -> list[Any]: ...


class MemoryProjection:
    """In-memory key→value store. State is built by subscribing to the event bus."""

    def __init__(self) -> None:
        self._store: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    async def put(self, path: str, value: dict[str, Any]) -> None:
        async with self._lock:
            self._store[path] = value

    async def read(self, path: str) -> Any:
        async with self._lock:
            return self._store.get(path)

    async def query(self, pattern: str, filters: dict[str, Any] | None = None) -> list[Any]:
        async with self._lock:
            items = [v for p, v in self._store.items() if fnmatch.fnmatch(p, pattern)]
        if filters:
            items = [
                item for item in items
                if all(item.get(k) == v for k, v in filters.items())
            ]
        return items


class VFS:
    """Mount drivers under path prefixes; reads dispatch to the deepest prefix."""

    def __init__(self, bus: EventBus):
        self._bus = bus
        self._mounts: dict[str, Driver] = {}
        self._watchers: list[tuple[str, Callable[[Event], Awaitable[None]]]] = []

    def mount(self, prefix: str, driver: Driver) -> None:
        if not prefix.endswith("/"):
            prefix = prefix + "/"
        self._mounts[prefix] = driver

    def _pick(self, path: str) -> tuple[str, Driver]:
        best = ""
        for prefix in self._mounts:
            if path.startswith(prefix) and len(prefix) > len(best):
                best = prefix
        if not best:
            raise KeyError(f"No driver mounted for path: {path}")
        return best, self._mounts[best]

    async def read(self, path: str) -> Any:
        _, drv = self._pick(path)
        return await drv.read(path)

    async def query(
        self, path_pattern: str, filters: dict[str, Any] | None = None
    ) -> list[Any]:
        results: list[Any] = []
        for drv in self._mounts.values():
            results.extend(await drv.query(path_pattern, filters))
        return results

    async def write(self, event: Event) -> None:
        """Writes go through the bus; projections update themselves via subscriptions."""
        await self._bus.publish(event)

    def watch(self, pattern: str, callback: Callable[[Event], Awaitable[None]]) -> None:
        self._bus.subscribe(pattern, callback)
