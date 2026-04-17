"""End-to-end: a full order flows through the hello domain and the trace is complete."""

from __future__ import annotations

from sct.app import seed_inventory
from sct.domains.hello.events import (
    COMMITMENT_CREATED,
    DOMAIN,
    MODULE,
    ORDER_RECEIVED,
)
from sct.kernel.events import Actor, ActorKind, new_event


async def test_sufficient_inventory_direct_commit(app):
    await seed_inventory(app, "SKU-A", 50)
    ev = new_event(
        domain=DOMAIN, module=MODULE, type=ORDER_RECEIVED,
        actor=Actor(kind=ActorKind.EXTERNAL, id="erp", name="erp"),
        payload={"order_id": "O-1", "customer": "X", "sku": "SKU-A",
                 "qty": 5, "required_days": 30},
    )
    await app.bus.publish(ev)
    await app.settle()

    commits = await app.syslog.query_events(domain=DOMAIN, type=COMMITMENT_CREATED)
    assert len(commits) == 1
    assert commits[0].payload["method"] == "from_stock"

    trace = await app.syslog.trace(ev.trace_id)
    types = [e.type for e in trace]
    # Ordered chain: order → workflow start → inventory policy → commit → workflow complete
    for expected in [ORDER_RECEIVED, "WorkflowStarted", "PolicyEvaluated", COMMITMENT_CREATED]:
        assert expected in types, f"{expected} not in {types}"


async def test_insufficient_inventory_goes_through_agent(app):
    await seed_inventory(app, "SKU-B", 5)
    ev = new_event(
        domain=DOMAIN, module=MODULE, type=ORDER_RECEIVED,
        actor=Actor(kind=ActorKind.EXTERNAL, id="erp", name="erp"),
        payload={"order_id": "O-2", "customer": "X", "sku": "SKU-B",
                 "qty": 100, "required_days": 30},
    )
    await app.bus.publish(ev)
    await app.settle()

    commits = await app.syslog.query_events(domain=DOMAIN, type=COMMITMENT_CREATED)
    assert len(commits) == 1
    assert commits[0].payload["method"] != "from_stock"

    trace_types = [e.type for e in await app.syslog.trace(ev.trace_id)]
    assert "AgentInvoked" in trace_types
    assert "ToolCalled" in trace_types
    assert "ToolReturned" in trace_types
    assert "AgentCompleted" in trace_types
    # At least three policy evaluations (inventory, earliest delivery, risk).
    assert trace_types.count("PolicyEvaluated") >= 3
