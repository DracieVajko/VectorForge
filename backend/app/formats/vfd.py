"""VFD project container.

``.vfd`` is VectorForge's native project format: a ZIP archive with a
manifest, structured JSON and assets. It stores editable project state, not
just exported SVG.

Security notes (docs/08 section 10, docs/14):
- archives are treated as untrusted input,
- path traversal and absolute paths are rejected,
- decompressed size is limited,
- per-file SHA-256 integrity is verified on read.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from app.version import __version__

VFD_FORMAT = "vectorforge"
FORMAT_VERSION = "0.1.0"
MANIFEST_NAME = "manifest.json"
PROJECT_NAME = "project.json"
DEFAULT_MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024


class VfdError(Exception):
    """Base error for VFD read/write problems."""


class VfdFormatError(VfdError):
    """The archive is malformed, unsafe or uses an unsupported format."""


class VfdIntegrityError(VfdError):
    """A file hash does not match the manifest."""


@dataclass(frozen=True)
class VfdManifest:
    format: str
    format_version: str
    application_version: str
    project_id: str
    created_at: str
    updated_at: str
    default_revision: str
    entries: Mapping[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "format_version": self.format_version,
            "application_version": self.application_version,
            "project_id": self.project_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "default_revision": self.default_revision,
            "entries": dict(self.entries),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VfdManifest:
        try:
            return cls(
                format=str(data["format"]),
                format_version=str(data["format_version"]),
                application_version=str(data["application_version"]),
                project_id=str(data["project_id"]),
                created_at=str(data["created_at"]),
                updated_at=str(data["updated_at"]),
                default_revision=str(data["default_revision"]),
                entries={str(k): str(v) for k, v in dict(data.get("entries", {})).items()},
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise VfdFormatError(f"manifest has a missing or invalid field: {exc}") from exc


@dataclass
class VfdArchive:
    manifest: VfdManifest
    project: dict[str, Any]
    assets: dict[str, bytes] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


def _safe_name(name: str) -> str:
    """Validate an archive member name; returns the normalized posix name."""
    normalized = name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or (pure.parts and ":" in pure.parts[0]):
        raise VfdFormatError(f"absolute path in archive: {name!r}")
    if any(part == ".." for part in pure.parts):
        raise VfdFormatError(f"path traversal in archive: {name!r}")
    if not pure.parts or pure.parts == (".",):
        raise VfdFormatError(f"invalid archive member: {name!r}")
    return str(pure)


def write_vfd(
    path: str | Path,
    project: Mapping[str, Any],
    assets: Mapping[str, bytes] | None = None,
    *,
    application_version: str = __version__,
    project_id: str | None = None,
    created_at: str | None = None,
    default_revision: str = "0001",
) -> VfdManifest:
    """Write a VFD archive and return its manifest."""
    assets = dict(assets or {})
    timestamp = _now()
    manifest = VfdManifest(
        format=VFD_FORMAT,
        format_version=FORMAT_VERSION,
        application_version=application_version,
        project_id=project_id or f"prj-{uuid.uuid4().hex}",
        created_at=created_at or timestamp,
        updated_at=timestamp,
        default_revision=default_revision,
    )

    project_bytes = _json_bytes(dict(project))
    normalized: dict[str, bytes] = {}
    for name, data in assets.items():
        safe = _safe_name(name)
        if safe in (MANIFEST_NAME, PROJECT_NAME):
            raise VfdFormatError(
                f"asset name clashes with a reserved archive member: {name!r}"
            )
        if safe in normalized:
            raise VfdFormatError(f"duplicate archive member: {safe!r}")
        normalized[safe] = data
    payload: dict[str, bytes] = {PROJECT_NAME: project_bytes, **normalized}
    entries = {name: _sha256(data) for name, data in payload.items()}
    manifest = replace(manifest, entries=entries)

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Write to a sibling temp file and replace the destination only after the
    # archive has been read back successfully. An interrupted write can never
    # leave a half-written project at the destination path.
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFEST_NAME, _json_bytes(manifest.to_dict()))
            for name, data in payload.items():
                archive.writestr(_safe_name(name), data)
        read_vfd(temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def read_vfd(
    path: str | Path,
    *,
    max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    verify_integrity: bool = True,
) -> VfdArchive:
    """Read and validate a VFD archive."""
    try:
        archive = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise VfdFormatError(f"not a valid VFD archive: {path}") from exc

    with archive:
        infos = archive.infolist()
        total = sum(info.file_size for info in infos)
        if total > max_uncompressed_bytes:
            raise VfdFormatError(
                f"archive expands to {total} bytes, limit is {max_uncompressed_bytes}"
            )

        contents: dict[str, bytes] = {}
        for info in infos:
            if info.is_dir():
                continue
            name = _safe_name(info.filename)
            if name in contents:
                raise VfdFormatError(f"duplicate archive member: {name!r}")
            try:
                contents[name] = archive.read(info)
            except (zipfile.BadZipFile, OSError) as exc:
                raise VfdFormatError(
                    f"could not read archive member {name!r}: {exc}"
                ) from exc

    if MANIFEST_NAME not in contents:
        raise VfdFormatError("archive has no manifest.json")
    if PROJECT_NAME not in contents:
        raise VfdFormatError("archive has no project.json")

    try:
        manifest = VfdManifest.from_dict(json.loads(contents[MANIFEST_NAME]))
    except json.JSONDecodeError as exc:
        raise VfdFormatError("manifest.json is not valid JSON") from exc
    if manifest.format != VFD_FORMAT:
        raise VfdFormatError(f"unsupported project format: {manifest.format!r}")

    if verify_integrity:
        for name, expected in manifest.entries.items():
            if name not in contents:
                raise VfdIntegrityError(f"file listed in manifest is missing: {name!r}")
            if _sha256(contents[name]) != expected:
                raise VfdIntegrityError(f"hash mismatch for {name!r}")

    try:
        project = json.loads(contents[PROJECT_NAME])
    except json.JSONDecodeError as exc:
        raise VfdFormatError("project.json is not valid JSON") from exc
    if not isinstance(project, dict):
        raise VfdFormatError("project.json must contain a JSON object")

    assets = {
        name: data
        for name, data in contents.items()
        if name not in (MANIFEST_NAME, PROJECT_NAME)
    }
    return VfdArchive(manifest=manifest, project=project, assets=assets)
