"""The release job publishes exactly the files the documentation names."""

from __future__ import annotations

import hashlib
import importlib.util
import re
from pathlib import Path

import pytest

from app import __version__

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "collect_release", ROOT / "scripts/tools/collect_release.py"
)
assert SPEC and SPEC.loader
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    folder = tmp_path / "assets"
    (folder / "nsis").mkdir(parents=True)
    for name in release.installer_names(__version__):
        (folder / "nsis" / name).write_text(name, encoding="utf-8")
    return folder


def test_checksums_cover_every_installer(assets, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(release, "release_notes", lambda _version: "notes\n")
    release.collect(f"v{__version__}", assets, tmp_path / "out")
    lines = (tmp_path / "out/SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = dict(reversed(line.split("  ")) for line in lines)
    assert set(listed) == release.installer_names(__version__)
    for name, digest in listed.items():
        assert digest == hashlib.sha256((tmp_path / "out" / name).read_bytes()).hexdigest()


def test_wrong_tag_or_missing_installer_stops_the_release(assets, tmp_path) -> None:
    with pytest.raises(SystemExit, match="does not match"):
        release.collect("v9.9.9", assets, tmp_path / "out")
    next(assets.rglob("*.msi")).unlink()
    with pytest.raises(SystemExit, match=r"missing.*\.msi"):
        release.collect(f"v{__version__}", assets, tmp_path / "out")


@pytest.mark.parametrize("document", ["README.md", "docs/INSTALL.md"])
def test_documents_name_real_files_only(document) -> None:
    text = (ROOT / document).read_text(encoding="utf-8")
    named = set(re.findall(r"VectorForge[_-]\d[\w.-]*\.(?:exe|msi|dmg|AppImage|deb|rpm)", text))
    assert named, f"{document} names no installer"
    assert named <= release.installer_names(__version__)


def test_update_check_downloads_a_file_that_is_released() -> None:
    source = (ROOT / "apps/desktop/src-tauri/src/update.rs").read_text(encoding="utf-8")
    template = re.search(r'format!\("(VectorForge_\{version\}[^"]+)"\)', source)
    assert template
    name = template.group(1).replace("{version}", __version__)
    assert name in release.installer_names(__version__)


def test_ci_uploads_only_our_installers() -> None:
    """Tauri keeps its own ``linuxdeploy*.AppImage`` tools beside the bundles."""
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    uploaded = re.findall(
        r"release/bundle/(\S+\.(?:exe|msi|dmg|AppImage|deb|rpm))$", workflow, re.MULTILINE
    )
    assert len(uploaded) == len(release.SUFFIXES)
    assert all(pattern.startswith("*/VectorForge*.") for pattern in uploaded)
