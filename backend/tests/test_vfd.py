"""VFD project container tests."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app.formats.vfd import (
    FORMAT_VERSION,
    MANIFEST_NAME,
    PROJECT_NAME,
    VFD_FORMAT,
    VfdFormatError,
    VfdIntegrityError,
    VfdManifest,
    read_vfd,
    write_vfd,
)

PROJECT = {
    "name": "test-logo",
    "objects": [
        {"object_id": "obj-1", "type": "primitive", "geometry": {"type": "circle", "cx": 10, "cy": 20, "r": 5}},
    ],
}


def project_path(tmp_path: Path) -> Path:
    return tmp_path / "project.vfd"


def test_roundtrip_preserves_project_and_assets(tmp_path: Path) -> None:
    path = project_path(tmp_path)
    manifest = write_vfd(path, PROJECT, assets={"assets/source/original.png": b"PNG-DATA"})
    archive = read_vfd(path)

    assert archive.project == PROJECT
    assert archive.assets["assets/source/original.png"] == b"PNG-DATA"
    assert archive.manifest.format == VFD_FORMAT
    assert archive.manifest.format_version == FORMAT_VERSION
    assert archive.manifest.project_id == manifest.project_id
    assert PROJECT_NAME in archive.manifest.entries


def test_tampered_asset_fails_integrity(tmp_path: Path) -> None:
    path = project_path(tmp_path)
    write_vfd(path, PROJECT, assets={"assets/mask.bin": b"GOOD"})
    tampered = tmp_path / "tampered.vfd"
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(tampered, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "assets/mask.bin":
                data = b"EVIL"
            target.writestr(info.filename, data)

    with pytest.raises(VfdIntegrityError):
        read_vfd(tampered)


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    evil = tmp_path / "evil.vfd"
    manifest = write_vfd(project_path(tmp_path), PROJECT).to_dict()
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr(MANIFEST_NAME, json.dumps(manifest))
        archive.writestr(PROJECT_NAME, json.dumps(PROJECT))
        archive.writestr("../outside.txt", b"nope")

    with pytest.raises(VfdFormatError):
        read_vfd(evil)


def test_reserved_asset_names_are_rejected(tmp_path: Path) -> None:
    path = project_path(tmp_path)
    with pytest.raises(VfdFormatError):
        write_vfd(path, PROJECT, assets={"project.json": b"shadow"})
    with pytest.raises(VfdFormatError):
        write_vfd(path, PROJECT, assets={"./manifest.json": b"shadow"})
    assert not path.exists()


def test_duplicate_asset_names_after_normalization_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(VfdFormatError):
        write_vfd(
            project_path(tmp_path),
            PROJECT,
            assets={"assets\\a.bin": b"one", "assets/a.bin": b"two"},
        )


def test_size_limit_is_enforced(tmp_path: Path) -> None:
    path = project_path(tmp_path)
    write_vfd(path, PROJECT, assets={"assets/big.bin": b"x" * 4096})
    with pytest.raises(VfdFormatError):
        read_vfd(path, max_uncompressed_bytes=1024)


def test_missing_manifest_is_rejected(tmp_path: Path) -> None:
    broken = tmp_path / "broken.vfd"
    with zipfile.ZipFile(broken, "w") as archive:
        archive.writestr(PROJECT_NAME, json.dumps(PROJECT))

    with pytest.raises(VfdFormatError):
        read_vfd(broken)


def test_missing_archive_is_a_format_error(tmp_path: Path) -> None:
    with pytest.raises(VfdFormatError):
        read_vfd(tmp_path / "missing.vfd")


def test_write_is_atomic_and_replaces_a_corrupt_project(tmp_path: Path) -> None:
    destination = tmp_path / "project.vfd"
    destination.write_bytes(b"not a zip")

    manifest = write_vfd(destination, PROJECT)

    assert read_vfd(destination).manifest == manifest
    assert not (tmp_path / "project.vfd.tmp").exists()


def test_wrong_typed_manifest_field_is_rejected() -> None:
    with pytest.raises(VfdFormatError):
        VfdManifest.from_dict(
            {
                "format": "vectorforge",
                "format_version": "0.1.0",
                "application_version": "0.1.0",
                "project_id": "p",
                "created_at": "now",
                "updated_at": "now",
                "default_revision": "0001",
                "entries": 42,  # not a mapping
            }
        )
