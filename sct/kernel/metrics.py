"""In-memory metrics collector.

Keeps a tiny registry of counters and histograms updated from the event bus.
No OpenTelemetry dependency in Phase 0 — when we add one, swap this for an
exporter that reads from the event log directly (PRD §9: OTel is the plan).
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict, deque
from typing import Any, Deque

from .event_bus import EventBus
from .events import Event


class MetricsCollector:
    """Counters plus a rolling window of latencies (for p95 reporting)."""

    def __init__(self, latency_window: int = 1000):
        self._counts: Counter[str] = Counter()
        self._by_actor: dict[str, Counter[str]] = defaultdict(Counter)
        self._latencies: Deque[float] = deque(maxlen=latency_window)
        self._workflows_started = 0
        self._workflows_completed = 0
        self._workflows_failed = 0

    # --- writers (called by bus subscriber) ---------------------------------

    def record(self, event: Event) -> None:
        key = f"{event.domain}:{event.type}"
        self._counts[key] += 1
        self._by_actor[event.actor.kind.value][event.type] += 1
        if event.type == "WorkflowStarted":
            self._workflows_started += 1
        elif event.type == "WorkflowCompleted":
            self._workflows_completed += 1
        elif event.type == "WorkflowFailed":
            self._workflows_failed += 1

    def record_latency(self, seconds: float) -> None:
        self._latencies.append(seconds)

    # --- readers ------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        lat = sorted(self._latencies)
        p95 = lat[int(0.95 * len(lat))] if lat else None
        p50 = lat[int(0.5 * len(lat))] if lat else None
        return {
            "events_total": sum(self._counts.values()),
            "events_by_type": dict(self._counts),
            "events_by_actor_kind": {k: dict(v) for k, v in self._by_actor.items()},
            "workflows": {
                "started": self._workflows_started,
                "completed": self._workflows_completed,
                "failed": self._workflows_failed,
                "in_flight": self._workflows_started
                - self._workflows_completed
                - self._workflows_failed,
            },
            "publish_latency": {
                "samples": len(lat),
                "p50_ms": (p50 * 1000) if p50 is not None else None,
                "p95_ms": (p95 * 1000) if p95 is not None else None,
                "mean_ms": (statistics.mean(lat) * 1000) if lat else None,
            },
        }


def attach_metrics(bus: EventBus, metrics: MetricsCollector) -> None:
    """Subscribe the metrics collector to every event on the bus."""
    async def handler(event: Event) -> None:
        metrics.record(event)

    bus.subscribe("*:*:*", handler)
