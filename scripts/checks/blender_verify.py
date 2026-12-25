"""Verify our SVG exports by importing them into Blender (if installed).

Runs Blender headless on every `*-blender*.svg` and reports curve counts.
Skips with a clear message when Blender is not on PATH.

Usage (any OS, from the repository root): python scripts/checks/blender_verify.py
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORTS = ROOT / "testdata" / "exports"
SCRIPT = ROOT / "scripts" / "tools" / "blender_import_test.py"


def find_blender() -> str | None:
    found = shutil.which("blender")
    if found:
        return found
    for candidate in (
        Path("C:/Program Files/Blender Foundation"),
        Path("C:/Program Files/Blender"),
        Path("/Applications/Blender.app/Contents/MacOS"),
        Path.home() / "Applications",
        Path("/usr/bin"),
        Path("/usr/local/bin"),
        Path("/snap/bin"),
    ):
        if not candidate.exists():
            continue
        for name in ("blender.exe", "blender", "Blender"):
            matches = sorted(candidate.rglob(name), reverse=True)
            if matches:
                return str(matches[0])
    return None


def main() -> int:
    blender = find_blender()
    if blender is None:
        print("Blender not found - skipping the import verification.")
        print("Install Blender and re-run to check the SVG output in a real editor.")
        return 0

    files = sorted(EXPORTS.glob("*-blender*.svg"))
    if not files:
        print(f"No blender SVGs in {EXPORTS}. Run scripts/checks/export_all_formats.py first.")
        return 1

    print(f"Blender: {blender}")
    print(f"importing {len(files)} files\n")

    try:
        process = subprocess.run(
            [blender, "--background", "--factory-startup", "--python", str(SCRIPT), "--", *map(str, files)],
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        print("FAIL Blender timed out after 300s")
        return 1
    output = process.stdout + process.stderr

    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith(("---", "objects=", "FAIL", "splines:", "fill modes:")) or "files imported" in stripped:
            print(stripped)

    if process.returncode != 0:
        print("\nBlender reported failures.")
        return 1
    print("\nAll files imported into Blender.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
