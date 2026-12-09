"""VFD project container tests (stdlib unittest; pytest collects them too)."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.formats.vfd import (
    FORMAT_VERSION,
    MANIFEST_NAME,
    PROJECT_NAME,
    VFD_FORMAT,
    VfdFormatError,
    VfdIntegrityError,
    read_vfd,
    write_vfd,
)

PROJECT = {
    "name": "test-logo",
    "objects": [
        {"object_id": "obj-1", "type": "primitive", "geometry": {"type": "circle", "cx": 10, "cy": 20, "r": 5}},
    ],
}


class VfdRoundTripTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "project.vfd"

    def test_roundtrip_preserves_project_and_assets(self) -> None:
        manifest = write_vfd(self.path, PROJECT, assets={"assets/source/original.png": b"PNG-DATA"})
        archive = read_vfd(self.path)

        self.assertEqual(archive.project, PROJECT)
        self.assertEqual(archive.assets["assets/source/original.png"], b"PNG-DATA")
        self.assertEqual(archive.manifest.format, VFD_FORMAT)
        self.assertEqual(archive.manifest.format_version, FORMAT_VERSION)
        self.assertEqual(archive.manifest.project_id, manifest.project_id)
        self.assertIn(PROJECT_NAME, archive.manifest.entries)

    def test_tampered_asset_fails_integrity(self) -> None:
        write_vfd(self.path, PROJECT, assets={"assets/mask.bin": b"GOOD"})
        tampered = Path(self._tmp.name) / "tampered.vfd"
        with zipfile.ZipFile(self.path) as source, zipfile.ZipFile(tampered, "w") as target:
            for info in source.infolist():
                data = source.read(info)
                if info.filename == "assets/mask.bin":
                    data = b"EVIL"
                target.writestr(info.filename, data)

        with self.assertRaises(VfdIntegrityError):
            read_vfd(tampered)

    def test_path_traversal_is_rejected(self) -> None:
        evil = Path(self._tmp.name) / "evil.vfd"
        manifest = write_vfd(self.path, PROJECT).to_dict()
        with zipfile.ZipFile(evil, "w") as archive:
            archive.writestr(MANIFEST_NAME, json.dumps(manifest))
            archive.writestr(PROJECT_NAME, json.dumps(PROJECT))
            archive.writestr("../outside.txt", b"nope")

        with self.assertRaises(VfdFormatError):
            read_vfd(evil)

    def test_reserved_asset_names_are_rejected(self) -> None:
        with self.assertRaises(VfdFormatError):
            write_vfd(self.path, PROJECT, assets={"project.json": b"shadow"})
        with self.assertRaises(VfdFormatError):
            write_vfd(self.path, PROJECT, assets={"./manifest.json": b"shadow"})
        self.assertFalse(self.path.exists())

    def test_duplicate_asset_names_after_normalization_are_rejected(self) -> None:
        with self.assertRaises(VfdFormatError):
            write_vfd(
                self.path,
                PROJECT,
                assets={"assets\\a.bin": b"one", "assets/a.bin": b"two"},
            )

    def test_size_limit_is_enforced(self) -> None:
        write_vfd(self.path, PROJECT, assets={"assets/big.bin": b"x" * 4096})
        with self.assertRaises(VfdFormatError):
            read_vfd(self.path, max_uncompressed_bytes=1024)

    def test_missing_manifest_is_rejected(self) -> None:
        broken = Path(self._tmp.name) / "broken.vfd"
        with zipfile.ZipFile(broken, "w") as archive:
            archive.writestr(PROJECT_NAME, json.dumps(PROJECT))

        with self.assertRaises(VfdFormatError):
            read_vfd(broken)

    def test_wrong_typed_manifest_field_is_rejected(self) -> None:
        from app.formats.vfd import VfdManifest

        with self.assertRaises(VfdFormatError):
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


if __name__ == "__main__":
    unittest.main()
