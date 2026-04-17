"""Snapshot store — periodically dumped projection state, used for fast cold starts.

Phase 0 scope: a plain JSON file per projection. No incremental snapshots, no
rotation; on boot we always apply the snapshot then replay the full log (so
the snapshot is never authoritative, it's just a warm start).
"""

from __future__ import annotations

import json
from pathlib import Path

from .vfs import MemoryProjection


class SnapshotStore:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)

    async def save(self, name: str, projection: MemoryProjection) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{name}.json"
        async with projection._lock:  # noqa: SLF001 — intentional
            data = dict(projection._store)  # noqa: SLF001
        path.write_text(json.dumps(data, default=str), encoding="utf-8")
        return path

    async def load(self, name: str, projection: MemoryProjection) -> bool:
        path = self.dir / f"{name}.json"
        if not path.exists():
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, value in data.items():
            await projection.put(key, value)
        return True
