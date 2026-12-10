"""In-memory engine registry.

Engines register themselves with metadata; the orchestrator and the UI
discover capabilities from here. Later phases may persist this registry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.engine import Engine


@dataclass
class EngineMetadata:
    id: str
    category: str
    capabilities: list[str] = field(default_factory=list)
    local: bool = True
    requires_model: bool = False


@dataclass
class _Entry:
    engine: Engine
    metadata: EngineMetadata


class EngineRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}

    def register(self, engine: Engine, metadata: EngineMetadata) -> None:
        if metadata.id in self._entries:
            raise ValueError(f"engine already registered: {metadata.id}")
        self._entries[metadata.id] = _Entry(engine=engine, metadata=metadata)

    def get(self, engine_id: str) -> Engine | None:
        entry = self._entries.get(engine_id)
        return entry.engine if entry else None

    def engines(self) -> dict[str, Engine]:
        """All registered engines by id (used by the job manager)."""
        return {engine_id: entry.engine for engine_id, entry in self._entries.items()}

    def list(self) -> list[dict[str, Any]]:
        return [
            {
                "id": e.metadata.id,
                "category": e.metadata.category,
                "capabilities": list(e.metadata.capabilities),
                "local": e.metadata.local,
                "requires_model": e.metadata.requires_model,
                "version": e.engine.version,
            }
            for e in self._entries.values()
        ]


registry = EngineRegistry()
