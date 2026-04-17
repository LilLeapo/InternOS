"""Tiny domain entities for the Phase 0 demo."""

from __future__ import annotations

from pydantic import BaseModel


class Order(BaseModel):
    order_id: str
    customer: str
    sku: str
    qty: int
    required_days: int = 30  # days from now


class Commitment(BaseModel):
    order_id: str
    committed_eta_days: int
    method: str
    risk: str
    reason: str
