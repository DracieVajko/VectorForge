"""Shared harness for the six fuzz probe rounds.

Each ``fuzz_probeN.py`` keeps only its probes; a fresh ``Harness`` owns the
problem list, the per-probe error capture and the exit summary for one run,
so importing a probe module has no side effects. Run a round with:

    backend/.venv/Scripts/python scripts/fuzz/fuzz_probe.py
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Harness:
    """Collect failures for one probe run; the list stays local to the run."""

    def __init__(self) -> None:
        self.problems: list[str] = []

    def check(self, name: str, fn: Callable[[], None]) -> None:
        """Run one probe; a raised exception is the failure being probed for."""
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - a probe failing is the point
            self.problems.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
            traceback.print_exc(limit=2)

    def report(self) -> None:
        """Print the round summary and fail the process when any probe failed."""
        print()
        if self.problems:
            print(f"{len(self.problems)} PROBLEM(S) FOUND")
            for problem in self.problems:
                print(f"  - {problem}")
            raise SystemExit(1)
        print("No problems found in this round.")


__all__ = ["ROOT", "Harness"]
