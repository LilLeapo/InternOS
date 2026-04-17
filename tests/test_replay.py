"""Cold-start replay: projections rebuild from the event log."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from sct.app import boot, seed_inventory


async def test_inventory_projection_rebuilds_on_boot():
    tmp = Path(tempfile.mkdtemp(prefix="sct-replay-"))
    try:
        # Boot 1: seed inventory via an event, then close.
        app = await boot(data_dir=tmp)
        await seed_inventory(app, "SKU-A", 42)
        await seed_inventory(app, "SKU-B", 7)
        await app.settle()
        assert (await app.vfs.read("/inventory/SKU-A")) == {"on_hand": 42}
        await app.close()

        # Boot 2: projection is empty on construction; replay should restore it.
        app2 = await boot(data_dir=tmp)
        try:
            assert (await app2.vfs.read("/inventory/SKU-A")) == {"on_hand": 42}
            assert (await app2.vfs.read("/inventory/SKU-B")) == {"on_hand": 7}
        finally:
            await app2.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


async def test_replay_disabled_yields_empty_projection():
    tmp = Path(tempfile.mkdtemp(prefix="sct-noreplay-"))
    try:
        app = await boot(data_dir=tmp)
        await seed_inventory(app, "SKU-X", 10)
        await app.close()

        app2 = await boot(data_dir=tmp, replay=False)
        try:
            assert (await app2.vfs.read("/inventory/SKU-X")) is None
        finally:
            await app2.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
