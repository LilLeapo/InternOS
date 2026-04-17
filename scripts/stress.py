"""Stress test: pump 1000 orders through the skeleton (PRD P0 acceptance)."""

from __future__ import annotations

import asyncio
import random
import shutil
import statistics
import tempfile
import time
from pathlib import Path

from sct.app import boot, seed_inventory
from sct.domains.hello.events import COMMITMENT_CREATED, DOMAIN, MODULE, ORDER_RECEIVED
from sct.kernel.events import Actor, ActorKind, new_event

ORDER_COUNT = 1000


async def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="sct-stress-"))
    try:
        app = await boot(data_dir=tmp)
        try:
            rng = random.Random(42)
            for i in range(20):
                await seed_inventory(app, f"SKU-{i}", rng.randint(0, 200))

            external = Actor(
                kind=ActorKind.EXTERNAL, id="erp", name="ERP adapter"
            )

            start = time.perf_counter()
            latencies: list[float] = []
            for i in range(ORDER_COUNT):
                t0 = time.perf_counter()
                ev = new_event(
                    domain=DOMAIN,
                    module=MODULE,
                    type=ORDER_RECEIVED,
                    actor=external,
                    payload={
                        "order_id": f"O-{i:05d}",
                        "customer": f"C-{i % 10}",
                        "sku": f"SKU-{rng.randrange(20)}",
                        "qty": rng.randint(1, 300),
                        "required_days": rng.choice([15, 30, 45]),
                    },
                )
                await app.bus.publish(ev)
                latencies.append(time.perf_counter() - t0)

            await app.settle()
            elapsed = time.perf_counter() - start

            total_events = (await app.syslog.metrics())["events_total"]
            commitments = await app.syslog.query_events(
                domain=DOMAIN, type=COMMITMENT_CREATED, limit=ORDER_COUNT + 10
            )
            p95 = statistics.quantiles(latencies, n=20)[18] * 1000

            print(f"Orders submitted        : {ORDER_COUNT}")
            print(f"Commitments created     : {len(commitments)}")
            print(f"Total events persisted  : {total_events}")
            print(f"End-to-end wall time    : {elapsed:.2f}s")
            print(f"Throughput (publish)    : {ORDER_COUNT / elapsed:.0f} orders/s")
            print(f"Publish latency p95     : {p95:.2f} ms")

            assert len(commitments) == ORDER_COUNT, (
                f"Expected {ORDER_COUNT} commitments, got {len(commitments)}"
            )
            print("\nOK — 1000 events processed without loss.")
        finally:
            await app.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
