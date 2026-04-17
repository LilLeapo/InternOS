"""OrderPromiseReview — the Phase 0 end-to-end business workflow."""

from __future__ import annotations

from ...kernel.events import Actor, ActorKind, new_event
from ...kernel.scheduler import Scheduler, WorkflowContext
from . import events as E


def register(scheduler: Scheduler) -> None:
    scheduler.register_workflow(
        name="OrderPromiseReview",
        trigger_pattern=E.ORDER_RECEIVED_PATTERN,
        module=E.MODULE,
        fn=order_promise_review,
    )


async def order_promise_review(ctx: WorkflowContext) -> None:
    trigger = ctx.trigger_event
    order = trigger.payload  # {order_id, customer, sku, qty, required_days}

    # S1 — load context (from VFS projection)
    inventory = (await ctx.vfs.read(f"/inventory/{order['sku']}")) or {"on_hand": 0}

    # S2 — inventory sufficiency
    policy_ctx = {"qty": order["qty"], "on_hand": inventory["on_hand"]}
    inv = await ctx.policy.evaluate(
        "inventory_sufficiency", policy_ctx, parent=trigger, module=ctx.module
    )

    if inv.value["sufficient"]:
        # S3a — direct commitment, short path.
        await _commit(
            ctx,
            order=order,
            committed_eta_days=1,
            method="from_stock",
            risk="green",
            reason="Inventory sufficient",
        )
        return

    # S4-S6 — earliest delivery
    delivery = await ctx.policy.evaluate(
        "earliest_delivery_date",
        {"gap": inv.value["gap"]},
        parent=trigger,
        module=ctx.module,
    )

    # S7 — risk classification
    risk = await ctx.policy.evaluate(
        "risk_classify",
        {
            "gap": inv.value["gap"],
            "required_days": order["required_days"],
            "earliest_delivery_days": delivery.value["earliest_delivery_days"],
        },
        parent=trigger,
        module=ctx.module,
    )

    # S8 — agent-driven options
    agent_out = await ctx.agents.invoke_agent(
        "DeliveryOptionAgent",
        inputs={
            "order_id": order["order_id"],
            "earliest_delivery_days": delivery.value["earliest_delivery_days"],
            "risk_level": risk.value["level"],
            "customer": order["customer"],
        },
        parent=trigger,
        module=ctx.module,
    )
    options = agent_out.get("ranked_options") or []
    if not options:
        chosen = {
            "method": "standard_sea",
            "eta_days": delivery.value["earliest_delivery_days"],
            "risk": risk.value["level"],
            "reason": "Fallback — no agent options",
        }
    else:
        chosen = options[0]

    await _commit(
        ctx,
        order=order,
        committed_eta_days=int(chosen["eta_days"]),
        method=chosen["method"],
        risk=chosen.get("risk", risk.value["level"]),
        reason=chosen.get("reason", "agent-selected"),
    )


async def _commit(
    ctx: WorkflowContext,
    *,
    order: dict,
    committed_eta_days: int,
    method: str,
    risk: str,
    reason: str,
) -> None:
    await ctx.bus.publish(
        new_event(
            domain=ctx.domain,
            module=ctx.module,
            type=E.COMMITMENT_CREATED,
            actor=Actor(kind=ActorKind.SYSTEM, id="workflow", name=ctx.workflow_name),
            payload={
                "order_id": order["order_id"],
                "committed_eta_days": committed_eta_days,
                "method": method,
                "risk": risk,
                "reason": reason,
            },
            parent=ctx.trigger_event,
        )
    )
