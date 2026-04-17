"""Policies for the hello domain. Pure functions — no side effects."""

from __future__ import annotations

from typing import Any

from ...kernel.module_loader import PolicyEngine


def register(engine: PolicyEngine) -> None:
    @engine.policy("inventory_sufficiency", "1.0")
    def inventory_sufficiency(ctx: dict[str, Any]) -> dict[str, Any]:
        """Is inventory enough to cover the order?"""
        qty = int(ctx["qty"])
        on_hand = int(ctx.get("on_hand", 0))
        return {"sufficient": on_hand >= qty, "gap": max(0, qty - on_hand)}

    @engine.policy("earliest_delivery_date", "1.0")
    def earliest_delivery_date(ctx: dict[str, Any]) -> dict[str, Any]:
        """If insufficient, how many days until we can deliver?"""
        gap = int(ctx.get("gap", 0))
        # Trivial model: lead time scales with gap, capped.
        days = min(60, 14 + gap // 10)
        return {"earliest_delivery_days": days}

    @engine.policy("risk_classify", "1.0")
    def risk_classify(ctx: dict[str, Any]) -> dict[str, Any]:
        """Map a numeric gap + required date to a risk colour."""
        gap = int(ctx.get("gap", 0))
        required = int(ctx.get("required_days", 30))
        earliest = int(ctx.get("earliest_delivery_days", required))
        if gap == 0:
            return {"level": "green", "factors": []}
        if earliest > required + 7:
            return {"level": "red", "factors": ["late", "shortage"]}
        if earliest > required:
            return {"level": "yellow", "factors": ["tight"]}
        return {"level": "green", "factors": []}
