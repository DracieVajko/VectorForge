"""Engine contract shared by every VectorForge engine.

Phase 0 uses dataclasses so the contract is importable without third-party
dependencies. API-facing schemas may use pydantic in later phases.

See docs/15_API_AND_PLUGIN_CONTRACTS.md.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from app.core.cancellation import CancellationToken


@dataclass
class EngineContext:
    """Execution context passed to an engine.

    ``inputs`` carries the resolved outputs of upstream workflow nodes;
    ``params`` stays the node's own validated configuration. ``cancellation``
    is the single cooperative cancellation contract.
    """

    project_id: str
    job_id: str
    input_asset_id: str
    node_id: str = ""
    inputs: Mapping[str, EngineResult] = field(default_factory=dict)
    cancellation: CancellationToken = field(default_factory=CancellationToken)


@dataclass
class EngineResult:
    """Normalized result returned by every engine."""

    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@runtime_checkable
class Engine(Protocol):
    """Contract every engine plugin implements."""

    id: str
    version: str
    capabilities: set[str]

    def get_schema(self) -> dict[str, Any]:
        """Return the JSON schema (with UI metadata) for this engine's settings."""
        ...

    async def initialize(self, config: dict[str, Any]) -> None:
        """Prepare the engine with validated configuration."""
        ...

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        """Run the engine and return a normalized result."""
        ...

    async def shutdown(self) -> None:
        """Release resources."""
        ...
