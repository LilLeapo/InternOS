"""Snapshot save/load round-trip for MemoryProjection."""

from __future__ import annotations

from pathlib import Path

from sct.kernel.snapshots import SnapshotStore
from sct.kernel.vfs import MemoryProjection


async def test_snapshot_round_trip(tmp_path: Path):
    p = MemoryProjection()
    await p.put("/inventory/A", {"on_hand": 5})
    await p.put("/inventory/B", {"on_hand": 0})

    store = SnapshotStore(tmp_path / "snaps")
    saved = await store.save("inventory", p)
    assert saved.exists()

    # Fresh projection, load from disk.
    restored = MemoryProjection()
    assert await store.load("inventory", restored) is True
    assert (await restored.read("/inventory/A")) == {"on_hand": 5}
    assert (await restored.read("/inventory/B")) == {"on_hand": 0}


async def test_snapshot_missing_file_returns_false(tmp_path: Path):
    p = MemoryProjection()
    store = SnapshotStore(tmp_path / "does_not_exist")
    assert await store.load("inventory", p) is False
