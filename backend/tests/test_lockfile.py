"""The dependency lock keeps frozen sidecar builds reproducible."""

from __future__ import annotations

import re
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / "requirements.lock"
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][^\s]*)$")


def pins() -> dict[str, str]:
    found: dict[str, str] = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = PIN.match(line)
        assert match, f"not an exact pin: {line!r}"
        name, version = match.groups()
        assert name.lower() not in found, f"duplicate pin: {name}"
        found[name.lower()] = version
    return found


class TestRequirementsLock:
    def test_every_line_is_an_exact_pin(self) -> None:
        assert len(pins()) >= 10

    def test_runtime_dependencies_are_pinned(self) -> None:
        locked = pins()
        for name in ("fastapi", "uvicorn", "pydantic", "fonttools", "pillow"):
            assert name in locked, f"{name} is missing from the lock"

    def test_lock_is_sorted(self) -> None:
        names = list(pins())
        assert names == sorted(names)

    def test_declared_dependency_versions_match_the_lock(self) -> None:
        # pyproject declares lower bounds; the lock must satisfy them.
        import tomllib

        project = tomllib.loads(
            (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
        )
        from packaging.requirements import Requirement

        locked = pins()
        for raw in project["project"]["dependencies"]:
            requirement = Requirement(raw)
            if requirement.specifier and requirement.name.lower() in locked:
                assert requirement.specifier.contains(
                    locked[requirement.name.lower()]
                ), f"{raw} is not satisfied by the lock"
