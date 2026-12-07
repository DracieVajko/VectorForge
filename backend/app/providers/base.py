"""Local and cloud AI provider contract.

Providers are capability-addressed: an engine asks for e.g. ``vision.segmentation``
and the provider manager selects a compatible model or API.

See docs/15_API_AND_PLUGIN_CONTRACTS.md.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class AIProvider(Protocol):
    id: str
    capabilities: set[str]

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
        inputs: dict[str, Any],
        options: dict[str, Any],
    ) -> dict[str, Any]:
        """Run one capability request against a model."""
        ...

    async def cancel(self, job_id: str) -> bool:
        """Cancel a running request if the provider supports it."""
        ...
