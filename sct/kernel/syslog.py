"""Syslog — audit, trace, and decision-chain reconstruction (PRD §3.7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING

from .event_log import EventLog
from .events import Event

if TYPE_CHECKING:
    from .metrics import MetricsCollector


@dataclass
class TraceNode:
    event: Event
    children: list["TraceNode"] = field(default_factory=list)

    def pretty(self, indent: int = 0) -> str:
        pad = "  " * indent
        ev = self.event
        line = f"{pad}- {ev.type} by {ev.actor.kind.value}:{ev.actor.id}"
        if ev.payload:
            # Keep payload rendering short
            snippet = _short(ev.payload)
            if snippet:
                line += f"  {snippet}"
        parts = [line]
        for c in self.children:
            parts.append(c.pretty(indent + 1))
        return "\n".join(parts)


class Syslog:
    def __init__(
        self, event_log: EventLog, metrics: "MetricsCollector | None" = None
    ):
        self._log = event_log
        self._metrics = metrics

    async def trace(self, trace_id: str) -> list[Event]:
        return await self._log.by_trace(trace_id)

    async def trace_tree(self, trace_id: str) -> list[TraceNode]:
        """Reconstruct the causal tree by parent_event_id."""
        events = await self._log.by_trace(trace_id)
        nodes: dict[str, TraceNode] = {
            e.event_id: TraceNode(event=e) for e in events
        }
        roots: list[TraceNode] = []
        for e in events:
            node = nodes[e.event_id]
            if e.parent_event_id and e.parent_event_id in nodes:
                nodes[e.parent_event_id].children.append(node)
            else:
                roots.append(node)
        return roots

    async def explain(self, trace_id: str) -> str:
        roots = await self.trace_tree(trace_id)
        return "\n".join(r.pretty() for r in roots) if roots else "(no events)"

    async def query_events(self, **filters: Any) -> list[Event]:
        return await self._log.query(**filters)

    async def metrics(self) -> dict[str, Any]:
        """Combined view: persisted counts + live collector (if attached)."""
        result: dict[str, Any] = {"events_persisted": await self._log.count()}
        if self._metrics is not None:
            result.update(self._metrics.snapshot())
        return result


def _short(payload: dict[str, Any], maxlen: int = 120) -> str:
    keys = list(payload.keys())[:4]
    s = ", ".join(f"{k}={payload[k]!r}" for k in keys)
    if len(payload) > len(keys):
        s += ", …"
    if len(s) > maxlen:
        s = s[:maxlen] + "…"
    return s
