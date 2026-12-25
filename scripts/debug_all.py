"""Run every verification and debug probe in one go.

Exit code 0 only when all suites pass.

Usage (any OS, from the repository root)::

    python scripts/debug_all.py

Uses ``backend/.venv`` when present (Windows ``Scripts/`` or POSIX ``bin/``)
and falls back to the Python running this script.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _venv_python() -> Path:
    for candidate in (
        ROOT / "backend" / ".venv" / "Scripts" / "python.exe",
        ROOT / "backend" / ".venv" / "bin" / "python",
        ROOT / "backend" / ".venv" / "bin" / "python3",
    ):
        if candidate.exists():
            return candidate
    return Path(sys.executable)


PYTHON = _venv_python()

SUITES: list[tuple[str, list[str], Path]] = [
    ("pytest", ["-m", "pytest", "-q"], ROOT / "backend"),
    ("ruff", ["-m", "ruff", "check", ".", "../scripts"], ROOT / "backend"),
    ("analyze samples", ["../scripts/checks/analyze_samples.py"], ROOT / "backend"),
    ("verify pipeline", ["../scripts/checks/verify_pipeline.py"], ROOT / "backend"),
    ("svg quality", ["../scripts/checks/check_svg_quality.py"], ROOT / "backend"),
    ("csp smoke", ["../scripts/checks/csp_smoke.py"], ROOT / "backend"),
    ("csp window", ["../scripts/checks/csp_window_smoke.py"], ROOT / "backend"),
    ("svg roundtrip", ["../scripts/checks/check_svg_roundtrip.py"], ROOT / "backend"),
    ("reconstruct samples", ["../scripts/checks/reconstruct_samples.py"], ROOT / "backend"),
    ("export all formats", ["../scripts/checks/export_all_formats.py"], ROOT / "backend"),
    ("pdf vector check", ["../scripts/checks/check_pdf_vector.py"], ROOT / "backend"),
    ("fidelity", ["../scripts/checks/measure_fidelity.py"], ROOT / "backend"),
    ("benchmark v2", ["../scripts/checks/benchmark_v2.py"], ROOT / "backend"),
    ("e2e flow", ["../scripts/checks/e2e_flow.py"], ROOT / "backend"),
    ("fuzz round 1", ["../scripts/fuzz/fuzz_probe.py"], ROOT / "backend"),
    ("fuzz round 2", ["../scripts/fuzz/fuzz_probe2.py"], ROOT / "backend"),
    ("fuzz round 3", ["../scripts/fuzz/fuzz_probe3.py"], ROOT / "backend"),
    ("fuzz round 4", ["../scripts/fuzz/fuzz_probe4.py"], ROOT / "backend"),
    ("fuzz round 5", ["../scripts/fuzz/fuzz_probe5.py"], ROOT / "backend"),
    ("fuzz round 6", ["../scripts/fuzz/fuzz_probe6.py"], ROOT / "backend"),
    ("blender import", ["../scripts/checks/blender_verify.py"], ROOT / "backend"),
    ("ui tests", ["npm", "test"], ROOT / "apps" / "desktop"),
]


def main() -> int:
    results: list[tuple[str, bool, float, str]] = []
    for name, args, cwd in SUITES:
        start = time.perf_counter()
        if args[0].endswith(".py"):
            command = [str(PYTHON), *args]
        elif args[0] == "-m" and args[1] == "pytest":
            command = [str(PYTHON), "-m", "pytest", "-q"]
        elif args[0] == "-m":
            command = [str(PYTHON), "-m", *args[1:]]
        elif args[0] == "npm":
            command = ["npm.cmd" if os.name == "nt" else "npm", *args[1:]]
        else:
            command = [str(PYTHON), *args]
        try:
            process = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
                timeout=1800,
            )
        except subprocess.TimeoutExpired as exc:
            process = subprocess.CompletedProcess(
                command,
                124,
                exc.stdout or "",
                f"timed out after 1800s: {exc.cmd}",
            )
        elapsed = time.perf_counter() - start
        passed = process.returncode == 0
        tail = (process.stdout or process.stderr or "").strip().splitlines()
        summary = tail[-1] if tail else ""
        results.append((name, passed, elapsed, summary))
        status = "PASS" if passed else "FAIL"
        print(f"{status}  {name:<22} {elapsed:6.1f}s  {summary[:70]}")
        if not passed:
            print("      --- output tail ---")
            for line in tail[-15:]:
                print(f"      {line}")

    print()
    failed = [r for r in results if not r[1]]
    total_time = sum(r[2] for r in results)
    if failed:
        print(f"{len(results) - len(failed)}/{len(results)} suites passed ({total_time:.0f}s)")
        print("FAILED: " + ", ".join(r[0] for r in failed))
        return 1
    print(f"ALL {len(results)} suites passed in {total_time:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
