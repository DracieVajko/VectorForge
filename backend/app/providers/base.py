"""Local and cloud AI provider contract.

Providers are capability-addressed: an engine asks for e.g. ``vision.segmentation``
and the provider manager selects a compatible model or API.

See docs/15_API_AND_PLUGIN_CONTRACTS.md.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderResponse:
    """Normalized result returned by every provider."""

    provider_id: str
    model: str
    content: str
    usage: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


@runtime_checkable
class AIProvider(Protocol):
    """Contract every provider adapter implements.

    Adapters are structurally typed; assign an adapter to an
    ``AIProvider``-annotated variable in tests so type checkers catch drift.
    """

    id: str
    capabilities: frozenset[str]

    async def health(self) -> dict[str, Any]:
        """Return provider status and available runtimes."""
        ...

    async def list_models(self) -> list[dict[str, Any]]:
        """List installed/available models with capabilities and metadata."""
        ...

    async def generate(
        self,
        capability: str,
        model: str,
        inputs: Mapping[str, Any],
        options: Mapping[str, Any] | None = None,
    ) -> ProviderResponse:
        """Run one capability request against a model."""
        ...

    async def cancel(self, job_id: str) -> bool:
        """Cancel a running request if the provider supports it."""
        ...
