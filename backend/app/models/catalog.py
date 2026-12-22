"""Model catalog: manifests that describe downloadable models.

Model weights are never bundled with the application. Each manifest records
what the model is, which capabilities it provides, its license, checksum and
hardware requirements, so the Model Center can offer an explicit, informed
download (docs/06 and docs/11).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CATEGORIES = frozenset(
    {"vision", "segmentation", "ocr", "llm", "embedding", "geometry", "other"}
)
_HEX = frozenset("0123456789abcdef")


class CatalogError(Exception):
    """A manifest is malformed."""


@dataclass(frozen=True)
class ModelFile:
    """One file in a model distribution (config, tokenizer, weight shard...)."""

    path: str
    url: str
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        relative = Path(self.path)
        if (
            not self.path
            or relative.is_absolute()
            or ".." in relative.parts
            or "\\" in self.path
        ):
            raise CatalogError(f"unsafe model file path: {self.path!r}")
        if not self.url.startswith(("https://", "http://")):
            raise CatalogError(f"model file URL must be http(s): {self.url!r}")
        if len(self.sha256) != 64 or not set(self.sha256.lower()) <= _HEX:
            raise CatalogError(f"invalid sha256 for model file {self.path!r}")
        if self.size_bytes <= 0:
            raise CatalogError(f"size_bytes must be positive for {self.path!r}")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ModelFile:
        try:
            return cls(
                path=str(data["path"]),
                url=str(data["url"]),
                sha256=str(data["sha256"]),
                size_bytes=int(data["size_bytes"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise CatalogError(f"model file has a missing or invalid field: {exc}") from exc

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "url": self.url,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True)
class ModelManifest:
    id: str
    name: str
    category: str
    capabilities: tuple[str, ...]
    license: str
    source_url: str = ""
    sha256: str = ""
    size_bytes: int = 0
    runtimes: tuple[str, ...] = ()
    min_ram_gb: float = 0.0
    min_vram_gb: float = 0.0
    quantizations: tuple[str, ...] = ()
    description: str = ""
    files: tuple[ModelFile, ...] = ()

    def __post_init__(self) -> None:
        if not self.id:
            raise CatalogError("model id must not be empty")
        if self.category not in CATEGORIES:
            raise CatalogError(f"unknown model category: {self.category!r}")
        if not self.files:
            if len(self.sha256) != 64 or not set(self.sha256.lower()) <= _HEX:
                raise CatalogError(f"invalid sha256 for model {self.id!r}")
            if self.size_bytes <= 0:
                raise CatalogError(f"size_bytes must be positive for model {self.id!r}")
            if not self.source_url.startswith(("https://", "http://")):
                raise CatalogError(f"source_url must be http(s) for model {self.id!r}")
        if self.min_ram_gb < 0 or self.min_vram_gb < 0:
            raise CatalogError(f"hardware requirements must not be negative for {self.id!r}")

    @property
    def download_files(self) -> tuple[ModelFile, ...]:
        if self.files:
            return self.files
        return (ModelFile("model.bin", self.source_url, self.sha256, self.size_bytes),)

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.download_files)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "capabilities": list(self.capabilities),
            "license": self.license,
            "source_url": self.source_url,
            "sha256": self.sha256,
            "size_bytes": self.total_bytes,
            "runtimes": list(self.runtimes),
            "min_ram_gb": self.min_ram_gb,
            "min_vram_gb": self.min_vram_gb,
            "quantizations": list(self.quantizations),
            "description": self.description,
            "files": [item.to_dict() for item in self.files],
        }


@dataclass(frozen=True)
class ModelCatalog:
    models: tuple[ModelManifest, ...] = field(default_factory=tuple)

    def by_id(self, model_id: str) -> ModelManifest | None:
        return next((m for m in self.models if m.id == model_id), None)

    def by_capability(self, capability: str) -> list[ModelManifest]:
        return [m for m in self.models if capability in m.capabilities]


def manifest_from_dict(data: Mapping[str, Any]) -> ModelManifest:
    if not isinstance(data, Mapping):
        raise CatalogError(f"model manifest must be a JSON object, got {type(data).__name__}")
    try:
        raw_files = data.get("files", [])
        files = tuple(
            item if isinstance(item, ModelFile) else ModelFile.from_dict(item)
            for item in raw_files
        )
        return ModelManifest(
            id=str(data["id"]),
            name=str(data["name"]),
            category=str(data["category"]),
            capabilities=tuple(str(c) for c in data.get("capabilities", [])),
            license=str(data["license"]),
            source_url=str(data.get("source_url", files[0].url if files else "")),
            sha256=str(data.get("sha256", files[0].sha256 if files else "")),
            size_bytes=int(data.get("size_bytes", sum(f.size_bytes for f in files))),
            runtimes=tuple(str(r) for r in data.get("runtimes", [])),
            min_ram_gb=float(data.get("min_ram_gb", 0.0)),
            min_vram_gb=float(data.get("min_vram_gb", 0.0)),
            quantizations=tuple(str(q) for q in data.get("quantizations", [])),
            description=str(data.get("description", "")),
            files=files,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise CatalogError(f"manifest has a missing or invalid field: {exc}") from exc


def load_catalog(path: str | Path) -> ModelCatalog:
    """Load a catalog JSON file: ``{"models": [manifest, ...]}``."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError(f"could not read catalog {path!r}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CatalogError(f"catalog {path!r} is not valid JSON: {exc}") from exc
    if not isinstance(data, Mapping):
        raise CatalogError("catalog must be a JSON object with a 'models' list")
    raw_models = data.get("models")
    if not isinstance(raw_models, list):
        raise CatalogError("catalog must contain a 'models' list")
    manifests = tuple(manifest_from_dict(raw) for raw in raw_models)
    ids = [m.id for m in manifests]
    if len(ids) != len(set(ids)):
        raise CatalogError("catalog contains duplicate model ids")
    return ModelCatalog(manifests)
