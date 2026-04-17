"""Projections for the hello domain.

Projections are pure state views over the event stream. Each exposes an
`apply(event)` function the kernel can use for both:

  * **Live updates** — via an event-bus subscription.
  * **Cold-start rebuild** — by replaying the log on boot.
"""

from __future__ import annotations

from ...kernel.event_bus import EventBus
from ...kernel.events import Event
from ...kernel.vfs import MemoryProjection
from . import events as E


def attach_inventory(bus: EventBus, projection: MemoryProjection) -> None:
    """Subscribe the inventory projection to live InventoryChanged events."""
    bus.subscribe(E.INVENTORY_CHANGED_PATTERN, _applier(projection))


def _applier(projection: MemoryProjection):
    async def apply(event: Event) -> None:
        sku = event.payload.get("sku")
        on_hand = int(event.payload.get("on_hand", 0))
        if not sku:
            return
        await projection.put(f"/inventory/{sku}", {"on_hand": on_hand})

    return apply


def applier(projection: MemoryProjection):
    """Expose the same applier publicly for replay/rebuild paths."""
    return _applier(projection)
