"""Shared harness for the six fuzz probe rounds.

Each ``fuzz_probeN.py`` keeps only its probes; the problem list, the per-probe
error capture and the exit summary live here. Run a round with:

    backend/.venv/Scripts/python scripts/fuzz_probe.py
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

problems: list[str] = []


def check(name: str, fn) -> None:
    """Run one probe; a raised exception is the failure being probed for."""
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - a probe failing is the point
        problems.append(f"{name}: {type(exc).__name__}: {exc}")
        print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
        traceback.print_exc(limit=2)


def report() -> None:
    """Print the round summary and fail the process when any probe failed."""
    print()
    if problems:
        print(f"{len(problems)} PROBLEM(S) FOUND")
        for problem in problems:
            print(f"  - {problem}")
        raise SystemExit(1)
    print("No problems found in this round.")


__all__ = ["ROOT", "check", "problems", "report"]
