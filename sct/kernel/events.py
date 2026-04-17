"""Event schema — the canonical shape of every signal in the system (PRD §3.2)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ActorKind(str, Enum):
    SYSTEM = "system"
    AGENT = "agent"
    HUMAN = "human"
    EXTERNAL = "external"
    POLICY = "policy"


class Actor(BaseModel):
    kind: ActorKind
    id: str
    name: str = ""


class Event(BaseModel):
    """Every external signal, internal change, and human action is an event."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    parent_event_id: str | None = None
    domain: str
    module: str = ""
    type: str
    actor: Actor
    payload: dict[str, Any] = Field(default_factory=dict)
    context_ref: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    schema_version: Literal["1.0"] = "1.0"


def new_event(
    *,
    domain: str,
    type: str,
    actor: Actor,
    module: str = "",
    payload: dict[str, Any] | None = None,
    parent: Event | None = None,
    context_ref: str | None = None,
) -> Event:
    """Build a child event that inherits `trace_id` from its parent."""
    return Event(
        domain=domain,
        module=module,
        type=type,
        actor=actor,
        payload=payload or {},
        parent_event_id=parent.event_id if parent else None,
        trace_id=parent.trace_id if parent else str(uuid.uuid4()),
        context_ref=context_ref,
    )
