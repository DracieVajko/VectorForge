"""Capability-based provider routing.

Engines ask for a capability (e.g. ``vision.segmentation``); the routing
table decides which provider/model should serve it, with optional fallback
and an explicit user-approval flag for cloud calls (docs/archive/05, docs/15).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class RoutingError(Exception):
    """No usable provider for a capability."""


@dataclass(frozen=True)
class Route:
    capability: str
    primary: str
    fallback: str | None = None
    require_user_approval: bool = False


@dataclass(frozen=True)
class RoutingTable:
    routes: Mapping[str, Route]
    disabled_providers: frozenset[str] = frozenset()

    @classmethod
    def from_config(
        cls,
        data: Mapping[str, Any],
        disabled_providers: frozenset[str] = frozenset(),
    ) -> RoutingTable:
        if not isinstance(data, Mapping):
            raise RoutingError("routing config must be an object")
        raw_routes = data.get("routing", data)
        if not isinstance(raw_routes, Mapping):
            raise RoutingError("routing config must be an object")

        routes: dict[str, Route] = {}
        for capability, raw in raw_routes.items():
            if not isinstance(raw, Mapping):
                raise RoutingError(f"route for {capability!r} must be an object")
            primary = raw.get("primary")
            if not isinstance(primary, str) or not primary:
                raise RoutingError(f"route for {capability!r} needs a 'primary' provider")
            fallback = raw.get("fallback")
            if not isinstance(fallback, str) or fallback in ("", "none"):
                fallback = None
            routes[str(capability)] = Route(
                capability=str(capability),
                primary=primary,
                fallback=fallback,
                require_user_approval=bool(raw.get("require_user_approval", False)),
            )
        return cls(routes=routes, disabled_providers=disabled_providers)

    def route(self, capability: str) -> Route:
        route = self.routes.get(capability)
        if route is None:
            raise RoutingError(f"no route for capability: {capability!r}")
        return route

    def resolve(self, capability: str) -> list[str]:
        """Ordered provider candidates for a capability (primary, fallback).

        Disabled providers are skipped. Raises when nothing is usable.
        """
        route = self.route(capability)
        candidates = [
            provider
            for provider in (route.primary, route.fallback)
            if provider and provider not in self.disabled_providers
        ]
        if not candidates:
            raise RoutingError(
                f"all providers for {capability!r} are disabled: "
                f"{route.primary!r}, {route.fallback!r}"
            )
        return candidates

    def requires_approval(self, capability: str) -> bool:
        return self.route(capability).require_user_approval
