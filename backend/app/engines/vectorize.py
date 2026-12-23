"""Bridge to the Rust geometry core through the `vectorforge` CLI.

Contours extracted from an image are sent as one JSON request to the native
binary; it reconstructs each contour (primitive / polygon / Bézier / polyline)
and returns SVG. This is the Phase 0 IPC bridge (docs/04); the CLI is
replaceable by a long-running service later without changing this API.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


class NativeOptions(TypedDict, total=False):
    """Options understood by the Rust CLI (native/cli/src/main.rs).

    Keys are mirrored exactly; the CLI ignores nothing and defaults the rest.
    """

    tolerance: float
    polygon_max_vertices: int
    fit_curves: bool
    bezier_error: float
    corner_threshold: float
    design_passes: bool


class VectorizeError(Exception):
    """The native reconstruction CLI is missing, failed or returned junk."""


@dataclass(frozen=True)
class ContourReconstruction:
    method: str
    svg: str
    points: int


@dataclass(frozen=True)
class ReconstructionBatch:
    results: tuple[ContourReconstruction, ...]
    summary: Mapping[str, int]


Runner = Callable[[Sequence[str], str], subprocess.CompletedProcess]


CLI_TIMEOUT_SECONDS = 120


def _default_runner(args: Sequence[str], stdin: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(args),
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        timeout=CLI_TIMEOUT_SECONDS,
    )


def find_cli_executable() -> Path | None:
    """Locate the CLI: ``VECTORFORGE_CLI`` override, a bundled sibling, else the
    cargo debug build."""
    override = os.environ.get("VECTORFORGE_CLI")
    if override:
        path = Path(override)
        return path if path.exists() else None
    exe_name = "vectorforge.exe" if os.name == "nt" else "vectorforge"
    # A frozen sidecar (PyInstaller) ships the CLI next to its own executable.
    if getattr(sys, "frozen", False):
        sibling = Path(sys.executable).resolve().parent / exe_name
        return sibling if sibling.exists() else None
    root = Path(__file__).resolve().parents[3]
    candidate = root / "native" / "target" / "debug" / exe_name
    return candidate if candidate.exists() else None


def reconstruct_contours(
    contours: Iterable[Sequence[Sequence[float]]],
    *,
    options: NativeOptions | None = None,
    executable: str | Path | None = None,
    runner: Runner | None = None,
) -> ReconstructionBatch:
    """Reconstruct contours with the native geometry core."""
    request = json.dumps(
        {
            "contours": [[list(point) for point in contour] for contour in contours],
            "options": dict(options or {}),
        },
        ensure_ascii=False,
    )

    if executable is None:
        executable = find_cli_executable()
        if executable is None:
            raise VectorizeError(
                "vectorforge CLI not found; build it with `cargo build -p vectorforge-cli` "
                "or set VECTORFORGE_CLI"
            )

    try:
        result = (runner or _default_runner)([str(executable)], request)
    except subprocess.TimeoutExpired as exc:
        raise VectorizeError(
            f"vectorforge CLI timed out after {CLI_TIMEOUT_SECONDS}s"
        ) from exc
    if result.returncode != 0:
        raise VectorizeError(f"vectorforge CLI failed: {(result.stderr or '').strip()}")

    try:
        data = json.loads(result.stdout)
        results = tuple(
            ContourReconstruction(
                method=str(item["method"]),
                svg=str(item["svg"]),
                points=int(item["points"]),
            )
            for item in data["results"]
        )
        summary = {str(key): int(value) for key, value in data["summary"].items()}
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise VectorizeError("vectorforge CLI returned an unexpected payload") from exc

    return ReconstructionBatch(results=results, summary=summary)
