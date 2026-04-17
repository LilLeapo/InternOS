"""Module Loader / Policy Engine — pure-function rules, versioned (PRD §3.6)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Generic, TypeVar

from .event_bus import EventBus
from .events import Actor, ActorKind, Event, new_event

T = TypeVar("T")


@dataclass
class PolicyResult(Generic[T]):
    value: T
    policy_name: str
    policy_version: str
    confidence: float = 1.0


class PolicyEngine:
    def __init__(self, bus: EventBus, domain: str):
        self._bus = bus
        self._domain = domain
        # (name, version) -> callable
        self._policies: dict[tuple[str, str], Callable[..., Any]] = {}
        # name -> latest version
        self._latest: dict[str, str] = {}

    def register(self, name: str, version: str, fn: Callable[..., Any]) -> None:
        self._policies[(name, version)] = fn
        # Version order: simple "greater string wins" for demo; real use could parse semver.
        if name not in self._latest or version > self._latest[name]:
            self._latest[name] = version

    def policy(self, name: str, version: str = "1.0"):
        """Decorator form: @policy_engine.policy('inventory_sufficiency', '1.0')."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.register(name, version, fn)
            return fn

        return deco

    async def evaluate(
        self,
        name: str,
        context: dict[str, Any],
        *,
        parent: Event,
        version: str = "latest",
        module: str = "",
    ) -> PolicyResult[Any]:
        resolved = self._latest[name] if version == "latest" else version
        fn = self._policies.get((name, resolved))
        if fn is None:
            raise KeyError(f"No policy {name}@{resolved}")
        value = fn(context)  # Policies are pure synchronous functions
        result = PolicyResult(
            value=value, policy_name=name, policy_version=resolved
        )
        await self._bus.publish(
            new_event(
                domain=self._domain,
                module=module,
                type="PolicyEvaluated",
                actor=Actor(
                    kind=ActorKind.POLICY, id=name, name=f"{name}@{resolved}"
                ),
                payload={
                    "policy_name": name,
                    "policy_version": resolved,
                    "inputs": context,
                    "output": value,
                },
                parent=parent,
            )
        )
        return result

    def list_policies(self) -> list[tuple[str, str]]:
        return sorted(self._policies.keys())

    def rollback(self, name: str, to_version: str) -> None:
        if (name, to_version) not in self._policies:
            raise KeyError(f"Unknown policy version {name}@{to_version}")
        self._latest[name] = to_version
