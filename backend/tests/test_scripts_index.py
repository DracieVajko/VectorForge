"""The scripts index must mention every script (no undocumented sprawl)."""

from __future__ import annotations

from pathlib import Path


def test_every_script_has_an_index_row() -> None:
    root = Path(__file__).resolve().parents[2]
    scripts = root / "scripts"
    index = (scripts / "README.md").read_text(encoding="utf-8")
    missing = sorted(
        path.name for path in scripts.rglob("*.py") if path.name not in index
    )
    assert not missing, f"undocumented scripts: {', '.join(missing)}"
