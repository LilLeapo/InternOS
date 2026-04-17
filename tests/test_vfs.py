from __future__ import annotations

from pathlib import Path

from sct.kernel.event_bus import EventBus
from sct.kernel.event_log import EventLog
from sct.kernel.vfs import VFS, MemoryProjection


async def test_memory_projection_read_and_query(tmp_path: Path):
    log = EventLog(tmp_path / "e.db")
    await log.open()
    try:
        bus = EventBus(log)
        vfs = VFS(bus)
        inv = MemoryProjection()
        vfs.mount("/inventory", inv)
        await inv.put("/inventory/SKU-A", {"on_hand": 10})
        await inv.put("/inventory/SKU-B", {"on_hand": 0})

        assert (await vfs.read("/inventory/SKU-A")) == {"on_hand": 10}
        assert (await vfs.read("/inventory/SKU-missing")) is None

        results = await vfs.query("/inventory/*")
        assert len(results) == 2
    finally:
        await log.close()
