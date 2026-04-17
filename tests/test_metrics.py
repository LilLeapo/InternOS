"""MetricsCollector + Syslog.metrics aggregation."""

from __future__ import annotations

from sct.app import seed_inventory
from sct.domains.hello.events import DOMAIN, MODULE, ORDER_RECEIVED
from sct.kernel.events import Actor, ActorKind, new_event


async def test_metrics_count_events_and_workflows(app):
    await seed_inventory(app, "SKU-M", 50)
    ev = new_event(
        domain=DOMAIN, module=MODULE, type=ORDER_RECEIVED,
        actor=Actor(kind=ActorKind.EXTERNAL, id="erp", name="erp"),
        payload={"order_id": "O-M1", "customer": "X", "sku": "SKU-M",
                 "qty": 5, "required_days": 30},
    )
    await app.bus.publish(ev)
    await app.settle()

    snap = app.metrics.snapshot()
    assert snap["events_total"] >= 5
    assert snap["workflows"]["started"] >= 1
    assert snap["workflows"]["completed"] >= 1
    assert snap["workflows"]["failed"] == 0

    combined = await app.syslog.metrics()
    assert combined["events_persisted"] == snap["events_total"]
    assert combined["events_by_type"]
    assert "external" in combined["events_by_actor_kind"]
