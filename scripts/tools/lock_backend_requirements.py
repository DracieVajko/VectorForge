"""Regenerate backend/requirements.lock from the verified virtualenv.

The lock pins the exact runtime and packaging dependency closure (not dev
tools, not unrelated packages installed in the venv), so a frozen sidecar
build is reproducible.

Usage: backend/.venv/Scripts/python scripts/tools/lock_backend_requirements.py
"""

from __future__ import annotations

from importlib.metadata import distribution
from pathlib import Path

from packaging.markers import default_environment
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "backend" / "requirements.lock"

# What the shipped sidecar actually imports or bundles.
ROOTS = {
    "fastapi": set(),
    "uvicorn": {"standard"},
    "pydantic": set(),
    "fonttools": set(),
    "pillow": set(),
    "defusedxml": set(),
    "pyinstaller": set(),
}
PROJECT_NAMES = {"vectorforge-sidecar"}


def resolve() -> dict[str, str]:
    environment = default_environment()
    pins: dict[str, str] = {}
    requested_extras: dict[str, set[str]] = {}
    queue = [(name, extras) for name, extras in ROOTS.items()]

    while queue:
        name, extras = queue.pop()
        key = name.lower().replace("_", "-")
        known = requested_extras.setdefault(key, set())
        if extras <= known and key in pins:
            continue
        known |= extras
        dist = distribution(name)
        pins[key] = dist.version
        if not dist.requires:
            continue
        for raw in dist.requires:
            requirement = Requirement(raw)
            if requirement.marker is None:
                matches = True
            else:
                matches = any(
                    requirement.marker.evaluate({**environment, "extra": extra})
                    for extra in (extras or {""})
                )
            if matches:
                queue.append((requirement.name, requirement.extras))
    return pins



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    pins = resolve()
    lines = [
        "# Exact runtime + packaging dependency closure of the shipped sidecar.",
        "# Generated from the verified virtualenv; regenerate with",
        "#   backend/.venv/Scripts/python scripts/tools/lock_backend_requirements.py",
        "# Use it for reproducible installs and frozen builds:",
        '#   pip install -c backend/requirements.lock -e ".[dev]"',
    ]
    for name in sorted(pins):
        lines.append(f"{name}=={pins[name]}")
    atomic_write_text(LOCK, "\n".join(lines) + "\n")
    print(f"wrote {LOCK} ({len(pins)} pins)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
