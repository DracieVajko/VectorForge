"""In-memory engine registry.

Engines register themselves with metadata; the orchestrator and the UI
discover capabilities from here. The registry is constructed by
:func:`app.main.create_app` and injected into the routes and the job manager
(no process-global singleton), so tests can build their own instance.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.core.engine import Engine


@dataclass
class EngineMetadata:
    id: str
    category: str
    capabilities: Collection[str] = ()
    local: bool = True
    requires_model: bool = False


@dataclass(frozen=True)
class EngineSummary:
    """Typed projection of a registered engine, consumed by the API."""

    id: str
    category: str
    capabilities: list[str]
    local: bool
    requires_model: bool
    version: str


@dataclass
class _Entry:
    engine: Engine
    metadata: EngineMetadata


class EngineRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}

    def register(self, engine: Engine, metadata: EngineMetadata) -> None:
        if metadata.id != engine.id:
            raise ValueError(
                f"metadata id {metadata.id!r} does not match engine id {engine.id!r}"
            )
        if metadata.id in self._entries:
            raise ValueError(f"engine already registered: {metadata.id}")
        self._entries[metadata.id] = _Entry(engine=engine, metadata=metadata)

    def get(self, engine_id: str) -> Engine | None:
        entry = self._entries.get(engine_id)
        return entry.engine if entry else None

    def engines(self) -> dict[str, Engine]:
        """All registered engines by id (used by the job manager)."""
        return {engine_id: entry.engine for engine_id, entry in self._entries.items()}

    def summaries(self) -> Sequence[EngineSummary]:
        """Typed metadata for every registered engine, in registration order."""
        return [
            EngineSummary(
                id=entry.metadata.id,
                category=entry.metadata.category,
                capabilities=list(entry.metadata.capabilities),
                local=entry.metadata.local,
                requires_model=entry.metadata.requires_model,
                version=entry.engine.version,
            )
            for entry in self._entries.values()
        ]
