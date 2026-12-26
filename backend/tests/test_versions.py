"""One application version everywhere a user or an installer can see it."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "apps" / "desktop"


def test_every_manifest_states_the_same_version() -> None:
    def toml(path: Path) -> dict:
        return tomllib.loads(path.read_text(encoding="utf-8"))

    def data(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def locked(path: Path, prefix: str) -> set[str]:
        return {
            package["version"]
            for package in toml(path)["package"]
            if package["name"].startswith(prefix) and "source" not in package
        }

    versions = {
        "pyproject.toml": {toml(ROOT / "backend/pyproject.toml")["project"]["version"]},
        "package.json": {data(DESKTOP / "package.json")["version"]},
        "package-lock.json": {
            data(DESKTOP / "package-lock.json")["version"],
            data(DESKTOP / "package-lock.json")["packages"][""]["version"],
        },
        "tauri.conf.json": {data(DESKTOP / "src-tauri/tauri.conf.json")["version"]},
        "src-tauri/Cargo.toml": {toml(DESKTOP / "src-tauri/Cargo.toml")["package"]["version"]},
        "src-tauri/Cargo.lock": locked(DESKTOP / "src-tauri/Cargo.lock", "vectorforge"),
        **{
            f"native/{name}": {toml(ROOT / f"native/{name}/Cargo.toml")["package"]["version"]}
            for name in ("cli", "geometry-core", "svg-core")
        },
        "native/Cargo.lock": locked(ROOT / "native/Cargo.lock", "vectorforge"),
        "openapi.json": {data(DESKTOP / "openapi.json")["info"]["version"]},
    }
    wrong = {name: found for name, found in versions.items() if found != {__version__}}
    assert not wrong, f"expected {__version__}: {wrong}"


def test_changelog_describes_this_version() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[?{re.escape(__version__)}\b", changelog, re.MULTILINE)
