"""Append-only event log backed by SQLite (WAL) — the system of record."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

import aiosqlite

from .events import Event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id        TEXT PRIMARY KEY,
    trace_id        TEXT NOT NULL,
    parent_event_id TEXT,
    domain          TEXT NOT NULL,
    module          TEXT NOT NULL,
    type            TEXT NOT NULL,
    actor_kind      TEXT NOT NULL,
    actor_id        TEXT NOT NULL,
    actor_name      TEXT NOT NULL,
    payload         TEXT NOT NULL,   -- JSON
    context_ref     TEXT,
    timestamp       TEXT NOT NULL,
    schema_version  TEXT NOT NULL,
    seq             INTEGER NOT NULL -- monotonic insertion order
);
CREATE INDEX IF NOT EXISTS idx_events_trace     ON events(trace_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_dom_type  ON events(domain, type, seq);
CREATE INDEX IF NOT EXISTS idx_events_ts        ON events(timestamp);
"""


class EventLog:
    """Append-only event store. One DB file per domain (Phase 0: one global file)."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._db: aiosqlite.Connection | None = None
        self._seq = 0

    async def open(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.execute("PRAGMA journal_mode=WAL;")
        await self._db.execute("PRAGMA synchronous=NORMAL;")
        for stmt in filter(None, (s.strip() for s in _SCHEMA.strip().split(";"))):
            await self._db.execute(stmt)
        await self._db.commit()
        async with self._db.execute("SELECT COALESCE(MAX(seq), 0) FROM events") as cur:
            row = await cur.fetchone()
        self._seq = int(row[0]) if row else 0

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def append(self, event: Event) -> int:
        """Persist an event synchronously. Returns its sequence number."""
        assert self._db is not None, "EventLog.open() not called"
        self._seq += 1
        seq = self._seq
        await self._db.execute(
            """INSERT INTO events
               (event_id, trace_id, parent_event_id, domain, module, type,
                actor_kind, actor_id, actor_name, payload, context_ref,
                timestamp, schema_version, seq)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.event_id,
                event.trace_id,
                event.parent_event_id,
                event.domain,
                event.module,
                event.type,
                event.actor.kind.value,
                event.actor.id,
                event.actor.name,
                json.dumps(event.payload, default=str),
                event.context_ref,
                event.timestamp.isoformat(),
                event.schema_version,
                seq,
            ),
        )
        await self._db.commit()
        return seq

    async def by_trace(self, trace_id: str) -> list[Event]:
        return await self._select("WHERE trace_id = ? ORDER BY seq ASC", (trace_id,))

    async def query(
        self,
        *,
        domain: str | None = None,
        type: str | None = None,
        limit: int = 1000,
    ) -> list[Event]:
        clauses: list[str] = []
        params: list[Any] = []
        if domain:
            clauses.append("domain = ?")
            params.append(domain)
        if type:
            clauses.append("type = ?")
            params.append(type)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        return await self._select(f"{where} ORDER BY seq ASC LIMIT ?", tuple(params))

    async def count(self) -> int:
        assert self._db is not None
        async with self._db.execute("SELECT COUNT(*) FROM events") as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def replay(self, handler) -> int:
        """Call handler for every event in insertion order. Returns count processed."""
        events = await self._select("ORDER BY seq ASC", ())
        for ev in events:
            await handler(ev)
        return len(events)

    async def _select(self, tail: str, params: Iterable[Any]) -> list[Event]:
        assert self._db is not None
        sql = (
            "SELECT event_id, trace_id, parent_event_id, domain, module, type, "
            "actor_kind, actor_id, actor_name, payload, context_ref, timestamp, "
            "schema_version FROM events " + tail
        )
        async with self._db.execute(sql, tuple(params)) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(r) for r in rows]


def _row_to_event(row) -> Event:
    from .events import Actor, ActorKind

    (
        event_id,
        trace_id,
        parent_event_id,
        domain,
        module,
        type_,
        actor_kind,
        actor_id,
        actor_name,
        payload,
        context_ref,
        timestamp,
        schema_version,
    ) = row
    return Event.model_validate(
        {
            "event_id": event_id,
            "trace_id": trace_id,
            "parent_event_id": parent_event_id,
            "domain": domain,
            "module": module,
            "type": type_,
            "actor": Actor(kind=ActorKind(actor_kind), id=actor_id, name=actor_name),
            "payload": json.loads(payload) if payload else {},
            "context_ref": context_ref,
            "timestamp": timestamp,
            "schema_version": schema_version,
        }
    )
