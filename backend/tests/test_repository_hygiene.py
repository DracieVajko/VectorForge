"""Guard against source files being hidden from git by .gitignore rules.

A single unanchored ``models/`` rule kept ``backend/app/models`` out of the
repository for many commits, so CI failed with ``ModuleNotFoundError`` on every
platform even though the files existed locally. This test makes that class of
mistake loud instead of silent.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

SOURCE_DIRS = (
    "backend/app",
    "backend/tests",
    "apps/desktop/src",
    "apps/desktop/src-tauri/src",
    "native/geometry-core/src",
    "native/svg-core/src",
    "native/cli/src",
    "scripts",
    "shared",
)


def git_available() -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


@pytest.mark.skipif(not git_available(), reason="not a git checkout")
def test_no_source_directory_is_ignored() -> None:
    """Every source directory must be visible to git."""
    ignored: list[str] = []
    for relative in SOURCE_DIRS:
        target = ROOT / relative
        if not target.exists():
            continue
        result = subprocess.run(
            ["git", "check-ignore", "-q", relative],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            ignored.append(relative)
    assert not ignored, f"git ignores source directories: {ignored}"


@pytest.mark.skipif(not git_available(), reason="not a git checkout")
def test_models_package_is_tracked() -> None:
    """The Python package the app imports must actually be in the index."""
    result = subprocess.run(
        ["git", "ls-files", "backend/app/models"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    tracked = [line for line in result.stdout.splitlines() if line.endswith(".py")]
    assert tracked, "backend/app/models has no tracked Python files"


@pytest.mark.skipif(not git_available(), reason="not a git checkout")
def test_downloaded_model_dirs_are_still_ignored() -> None:
    """The data rules must keep working after being anchored to the root."""
    for pattern in ("models/", "datasets/"):
        result = subprocess.run(
            ["git", "check-ignore", "-q", pattern],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"{pattern} should still be ignored"
