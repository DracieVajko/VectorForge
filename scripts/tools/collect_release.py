"""Collect the installers of one release and write their checksums.

Usage (from the repository root, normally by the release job in CI)::

    python scripts/tools/collect_release.py v0.2.0 release-assets release-files

Stops when the tag is not the application version or when the set of installers
is not exactly the one README.md and docs/INSTALL.md promise. Writes
``SHA256SUMS`` into the output folder and ``release-notes.md`` beside it, taken
from CHANGELOG.md.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = {".exe", ".msi", ".dmg", ".AppImage", ".deb", ".rpm"}


def app_version() -> str:
    text = (ROOT / "backend/app/version.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"$', text, re.MULTILINE)
    if match is None:
        raise SystemExit("no version in backend/app/version.py")
    return match.group(1)


def installer_names(version: str) -> set[str]:
    """Every file a release offers, as Tauri names them."""
    return {
        f"VectorForge_{version}_x64-setup.exe",
        f"VectorForge_{version}_x64_en-US.msi",
        f"VectorForge_{version}_aarch64.dmg",
        f"VectorForge_{version}_x64.dmg",
        f"VectorForge_{version}_amd64.AppImage",
        f"VectorForge_{version}_amd64.deb",
        f"VectorForge-{version}-1.x86_64.rpm",
    }


def release_notes(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if match is None or not match.group(1).strip():
        raise SystemExit(f"CHANGELOG.md does not describe {version}")
    return match.group(1).strip() + "\n"


def collect(tag: str, source: Path, target: Path) -> None:
    version = app_version()
    if tag != f"v{version}":
        raise SystemExit(f"tag {tag} does not match the application version {version}")
    found = {path.name: path for path in source.rglob("*") if path.suffix in SUFFIXES}
    expected = installer_names(version)
    if set(found) != expected:
        missing, extra = sorted(expected - set(found)), sorted(set(found) - expected)
        raise SystemExit(f"wrong set of installers; missing: {missing}, unexpected: {extra}")

    target.mkdir(parents=True)
    lines = []
    for name in sorted(found):
        shutil.copy2(found[name], target / name)
        with open(target / name, "rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    (target / "SHA256SUMS").write_text("".join(lines), encoding="utf-8", newline="\n")
    (target.parent / "release-notes.md").write_text(
        release_notes(version), encoding="utf-8", newline="\n"
    )
    print("".join(lines), end="")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    collect(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
