"""Run the hello domain end-to-end. Feeds a handful of orders, prints the chain."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path

from sct.app import boot, seed_inventory
from sct.domains.hello.events import COMMITMENT_CREATED, DOMAIN, MODULE, ORDER_RECEIVED
from sct.kernel.events import Actor, ActorKind, new_event


ORDERS = [
    # (order_id, sku, qty, on_hand, required_days)
    ("O-1001", "SKU-A", 5, 20, 30),   # sufficient → direct
    ("O-1002", "SKU-B", 100, 10, 30), # insufficient, tight
    ("O-1003", "SKU-C", 500, 0, 15),  # insufficient, red
    ("O-1004", "SKU-A", 3, 20, 30),   # sufficient → direct
    ("O-1005", "SKU-D", 50, 5, 45),   # insufficient, yellow
]


async def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="sct-demo-"))
    try:
        app = await boot(data_dir=tmp)

        try:
            # Seed inventory projections.
            for _, sku, _, on_hand, _ in ORDERS:
                await seed_inventory(app, sku, on_hand)

            external = Actor(
                kind=ActorKind.EXTERNAL, id="erp", name="ERP adapter"
            )
            trace_ids: dict[str, str] = {}
            for order_id, sku, qty, _on_hand, required_days in ORDERS:
                ev = new_event(
                    domain=DOMAIN,
                    module=MODULE,
                    type=ORDER_RECEIVED,
                    actor=external,
                    payload={
                        "order_id": order_id,
                        "customer": "ACME",
                        "sku": sku,
                        "qty": qty,
                        "required_days": required_days,
                    },
                )
                trace_ids[order_id] = ev.trace_id
                await app.bus.publish(ev)

            # Wait for workflows + any pending subscriber tasks to settle.
            await app.settle()

            print("\n=== Decision chains ===\n")
            for order_id, trace_id in trace_ids.items():
                print(f"\n--- Order {order_id} (trace {trace_id[:8]}…) ---")
                print(await app.syslog.explain(trace_id))

            metrics = await app.syslog.metrics()
            commitments = await app.syslog.query_events(
                domain=DOMAIN, type=COMMITMENT_CREATED
            )
            print(f"\nTotal events: {metrics['events_total']}")
            print(f"Commitments created: {len(commitments)}")
        finally:
            await app.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
