"""VFD document model.

The editable project document stored in `project.json` inside a `.vfd`
archive (docs/08): vector objects, typed relationships, constraints and the
annotation event log. Everything here is plain data with validation - the
geometry itself lives in the Rust core.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import Any


def _known_fields(cls: type) -> set[str]:
    """Field names of a dataclass, excluding the ``extra`` overflow dict."""
    return {f.name for f in fields(cls)} - {"extra"}


def _extra(data: Mapping[str, Any], known: set[str]) -> dict[str, Any]:
    """Unknown fields are preserved, never silently discarded (docs/08)."""
    return {k: v for k, v in data.items() if k not in known}


def _optional_str(value: Any, name: str) -> str | None:
    """Optional string field: raw JSON must not leak into a str|None slot."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise DocumentError(f"{name} must be a string or null, got {type(value).__name__}")
    return value


def _optional_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DocumentError(f"{name} must be a number or null, got {type(value).__name__}")
    return float(value)


def _transform(value: Any) -> tuple[float, ...]:
    """The affine matrix must be exactly six numbers."""
    try:
        matrix = tuple(float(v) for v in (value or [1, 0, 0, 1, 0, 0]))
    except (TypeError, ValueError) as exc:
        raise DocumentError(f"transform must be six numbers: {exc}") from exc
    if len(matrix) != 6:
        raise DocumentError(f"transform must have 6 values, got {len(matrix)}")
    return matrix


def _collection(data: Mapping[str, Any], key: str) -> list[Any]:
    """A project member that must be a list (a .vfd archive is untrusted)."""
    value = data.get(key, [])
    if not isinstance(value, list):
        raise DocumentError(f"project {key!r} must be a list, got {type(value).__name__}")
    return value


def _entry(raw: Any, kind: str) -> Mapping[str, Any]:
    if not isinstance(raw, Mapping):
        raise DocumentError(f"{kind} entry must be an object, got {type(raw).__name__}")
    return raw

OBJECT_TYPES = frozenset({"primitive", "path", "text", "image-reference", "group"})
RELATIONSHIP_TYPES = frozenset(
    {
        "contains",
        "part_of",
        "aligned_with",
        "symmetric_to",
        "same_geometry_as",
        "same_stroke_as",
        "overlaps",
        "connected_to",
        "intentionally_asymmetric",
        "preserve",
    }
)
CONSTRAINT_STRENGTHS = frozenset({"hard", "soft"})
CONSTRAINT_STATUSES = frozenset({"proposed", "accepted", "rejected", "active"})
ORIGINS = frozenset({"ai", "user", "algorithm", "profile"})


class DocumentError(Exception):
    """The document is malformed."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class VectorObject:
    object_id: str
    type: str
    name: str = ""
    parent_id: str | None = None
    geometry: dict[str, Any] = field(default_factory=dict)
    style: dict[str, Any] = field(default_factory=dict)
    transform: tuple[float, ...] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    z_index: int = 0
    locked: bool = False
    visible: bool = True
    source_region_id: str | None = None
    confidence: float | None = None
    provenance: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.extra,
            "object_id": self.object_id,
            "type": self.type,
            "name": self.name,
            "parent_id": self.parent_id,
            "geometry": self.geometry,
            "style": self.style,
            "transform": list(self.transform),
            "z_index": self.z_index,
            "locked": self.locked,
            "visible": self.visible,
            "source_region_id": self.source_region_id,
            "confidence": self.confidence,
            "provenance": self.provenance,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VectorObject:
        try:
            return cls(
                object_id=str(data["object_id"]),
                type=str(data["type"]),
                name=str(data.get("name", "")),
                parent_id=_optional_str(data.get("parent_id"), "parent_id"),
                geometry=dict(data.get("geometry", {})),
                style=dict(data.get("style", {})),
                transform=_transform(data.get("transform")),
                z_index=int(data.get("z_index", 0)),
                locked=bool(data.get("locked", False)),
                visible=bool(data.get("visible", True)),
                source_region_id=_optional_str(data.get("source_region_id"), "source_region_id"),
                confidence=_optional_float(data.get("confidence"), "confidence"),
                provenance=dict(data.get("provenance", {})),
                extra=_extra(data, _known_fields(cls)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DocumentError(f"object has invalid field: {exc}") from exc


@dataclass
class Relationship:
    relationship_id: str
    type: str
    source_id: str
    target_id: str
    confidence: float = 0.0
    origin: str = "ai"
    confirmed: bool = False
    evidence: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.extra,
            "relationship_id": self.relationship_id,
            "type": self.type,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "confidence": self.confidence,
            "origin": self.origin,
            "confirmed": self.confirmed,
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Relationship:
        try:
            return cls(
                relationship_id=str(data["relationship_id"]),
                type=str(data["type"]),
                source_id=str(data["source_id"]),
                target_id=str(data["target_id"]),
                confidence=float(data.get("confidence", 0.0)),
                origin=str(data.get("origin", "ai")),
                confirmed=bool(data.get("confirmed", False)),
                evidence=str(data.get("evidence", "")),
                extra=_extra(data, _known_fields(cls)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DocumentError(f"relationship has invalid field: {exc}") from exc


@dataclass
class ConstraintRecord:
    constraint_id: str
    type: str
    object_ids: tuple[str, ...]
    strength: str = "soft"
    parameters: dict[str, Any] = field(default_factory=dict)
    weight: float = 1.0
    origin: str = "user"
    status: str = "proposed"
    created_at: str = field(default_factory=_now)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.extra,
            "constraint_id": self.constraint_id,
            "type": self.type,
            "object_ids": list(self.object_ids),
            "strength": self.strength,
            "parameters": self.parameters,
            "weight": self.weight,
            "origin": self.origin,
            "status": self.status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ConstraintRecord:
        try:
            return cls(
                constraint_id=str(data["constraint_id"]),
                type=str(data["type"]),
                object_ids=tuple(str(i) for i in data["object_ids"]),
                strength=str(data.get("strength", "soft")),
                parameters=dict(data.get("parameters", {})),
                weight=float(data.get("weight", 1.0)),
                origin=str(data.get("origin", "user")),
                status=str(data.get("status", "proposed")),
                created_at=str(data.get("created_at") or _now()),
                extra=_extra(data, _known_fields(cls)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DocumentError(f"constraint has invalid field: {exc}") from exc


@dataclass
class AnnotationRecord:
    annotation_id: str
    object_id: str
    action: str
    previous_value: Any = None
    new_value: Any = None
    timestamp: str = field(default_factory=_now)
    source_stage: str = ""
    note: str = ""
    training_eligible: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.extra,
            "annotation_id": self.annotation_id,
            "object_id": self.object_id,
            "action": self.action,
            "previous_value": self.previous_value,
            "new_value": self.new_value,
            "timestamp": self.timestamp,
            "source_stage": self.source_stage,
            "note": self.note,
            "training_eligible": self.training_eligible,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AnnotationRecord:
        try:
            return cls(
                annotation_id=str(data["annotation_id"]),
                object_id=str(data["object_id"]),
                action=str(data["action"]),
                previous_value=data.get("previous_value"),
                new_value=data.get("new_value"),
                timestamp=str(data.get("timestamp", _now())),
                source_stage=str(data.get("source_stage", "")),
                note=str(data.get("note", "")),
                training_eligible=bool(data.get("training_eligible", False)),
                extra=_extra(data, _known_fields(cls)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DocumentError(f"annotation has invalid field: {exc}") from exc


def annotations_to_jsonl(records: Iterable[AnnotationRecord]) -> str:
    return "\n".join(json.dumps(r.to_dict(), ensure_ascii=False) for r in records) + "\n"


def annotations_from_jsonl(text: str) -> list[AnnotationRecord]:
    records = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(AnnotationRecord.from_dict(json.loads(line)))
        except json.JSONDecodeError as exc:
            raise DocumentError(f"invalid annotation JSON on line {line_number}") from exc
    return records


@dataclass
class ProjectDocument:
    project_id: str
    name: str = ""
    objects: dict[str, VectorObject] = field(default_factory=dict)
    relationships: dict[str, Relationship] = field(default_factory=dict)
    constraints: dict[str, ConstraintRecord] = field(default_factory=dict)
    annotations: list[AnnotationRecord] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def add_object(self, obj: VectorObject) -> None:
        if obj.object_id in self.objects:
            raise DocumentError(f"duplicate object id: {obj.object_id!r}")
        self.objects[obj.object_id] = obj

    def validate(self) -> list[str]:
        """Return a list of problems (empty = valid)."""
        problems: list[str] = []
        for obj in self.objects.values():
            if obj.type not in OBJECT_TYPES:
                problems.append(f"object {obj.object_id!r}: unknown type {obj.type!r}")
            if obj.parent_id is not None and obj.parent_id not in self.objects:
                problems.append(
                    f"object {obj.object_id!r}: parent {obj.parent_id!r} does not exist"
                )
            if obj.parent_id == obj.object_id:
                problems.append(f"object {obj.object_id!r}: cannot be its own parent")
        for rel in self.relationships.values():
            if rel.type not in RELATIONSHIP_TYPES:
                problems.append(f"relationship {rel.relationship_id!r}: unknown type {rel.type!r}")
            for end in (rel.source_id, rel.target_id):
                if end not in self.objects:
                    problems.append(
                        f"relationship {rel.relationship_id!r}: object {end!r} does not exist"
                    )
        for con in self.constraints.values():
            if con.strength not in CONSTRAINT_STRENGTHS:
                problems.append(f"constraint {con.constraint_id!r}: invalid strength {con.strength!r}")
            if con.status not in CONSTRAINT_STATUSES:
                problems.append(f"constraint {con.constraint_id!r}: invalid status {con.status!r}")
            if con.origin not in ORIGINS:
                problems.append(f"constraint {con.constraint_id!r}: invalid origin {con.origin!r}")
            if not con.object_ids:
                problems.append(f"constraint {con.constraint_id!r}: references no objects")
            for object_id in con.object_ids:
                if object_id not in self.objects:
                    problems.append(
                        f"constraint {con.constraint_id!r}: object {object_id!r} does not exist"
                    )
        for annotation in self.annotations:
            if annotation.object_id not in self.objects:
                problems.append(
                    f"annotation {annotation.annotation_id!r}: object "
                    f"{annotation.object_id!r} does not exist"
                )
        return problems

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.extra,
            "project_id": self.project_id,
            "name": self.name,
            "objects": [o.to_dict() for o in self.objects.values()],
            "relationships": [r.to_dict() for r in self.relationships.values()],
            "constraints": [c.to_dict() for c in self.constraints.values()],
            "annotations": [a.to_dict() for a in self.annotations],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ProjectDocument:
        try:
            project_id = str(data["project_id"])
        except KeyError as exc:
            raise DocumentError("project is missing 'project_id'") from exc
        document = cls(
            project_id=project_id,
            name=str(data.get("name", "")),
            extra=_extra(data, _known_fields(cls)),
        )
        for raw in _collection(data, "objects"):
            document.add_object(VectorObject.from_dict(_entry(raw, "object")))
        for raw in _collection(data, "relationships"):
            rel = Relationship.from_dict(_entry(raw, "relationship"))
            if rel.relationship_id in document.relationships:
                raise DocumentError(f"duplicate relationship id: {rel.relationship_id!r}")
            document.relationships[rel.relationship_id] = rel
        for raw in _collection(data, "constraints"):
            con = ConstraintRecord.from_dict(_entry(raw, "constraint"))
            if con.constraint_id in document.constraints:
                raise DocumentError(f"duplicate constraint id: {con.constraint_id!r}")
            document.constraints[con.constraint_id] = con
        for raw in _collection(data, "annotations"):
            document.annotations.append(
                AnnotationRecord.from_dict(_entry(raw, "annotation"))
            )
        return document
