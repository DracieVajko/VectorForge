"""One-command development setup for Windows, macOS and Linux.

Usage (from the repository root)::

    python scripts/setup_dev.py
    python scripts/setup_dev.py --with-packaging   # also PyInstaller for installers
    python scripts/setup_dev.py --skip-frontend --skip-native

Creates ``backend/.venv`` with the locked dev dependencies, installs the
desktop UI dependencies and builds the native geometry CLI. Requires Python
3.12+, Node.js 22.19+ and Rust (for the native CLI and desktop shell).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DESKTOP = ROOT / "apps" / "desktop"
NATIVE = ROOT / "native"


def venv_python() -> Path:
    if os.name == "nt":
        return BACKEND / ".venv" / "Scripts" / "python.exe"
    return BACKEND / ".venv" / "bin" / "python"


def run(command: list[str], cwd: Path) -> None:
    shown = " ".join(str(part) for part in command)
    where = cwd.relative_to(ROOT) if cwd != ROOT else "."
    print(f"\n$ {shown}  ({where})")
    result = subprocess.run(command, cwd=cwd, check=False)
    if result.returncode != 0:
        raise SystemExit(f"Command failed with exit code {result.returncode}: {shown}")


def find_npm() -> str:
    for name in ("npm.cmd", "npm") if os.name == "nt" else ("npm",):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("npm was not found. Install Node.js 22.19+ and reopen the terminal.")


def check_node_version() -> None:
    node = shutil.which("node")
    if node is None:
        return
    result = subprocess.run([node, "-v"], capture_output=True, text=True, check=False)
    raw = result.stdout.strip().lstrip("v")
    try:
        major = int(raw.split(".", 1)[0])
    except ValueError:
        return
    if major < 22:
        print(f"Warning: Node.js {raw} found; VectorForge needs Node.js 22.19+.")


def setup_backend(with_packaging: bool) -> Path:
    python = venv_python()
    if not python.exists():
        run([sys.executable, "-m", "venv", str(BACKEND / ".venv")], ROOT)
    extras = "dev,packaging" if with_packaging else "dev"
    run([str(python), "-m", "pip", "install", "--upgrade", "pip"], BACKEND)
    run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "-c",
            "requirements.lock",
            "-e",
            f".[{extras}]",
        ],
        BACKEND,
    )
    return python


def setup_frontend() -> None:
    check_node_version()
    npm = find_npm()
    run([npm, "install", "--no-audit", "--no-fund"], DESKTOP)


def setup_native() -> None:
    cargo = shutil.which("cargo")
    if cargo is None:
        raise SystemExit(
            "cargo was not found. Install Rust stable and reopen the terminal."
        )
    run([cargo, "build", "-p", "vectorforge-cli"], NATIVE)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-packaging",
        action="store_true",
        help="also install PyInstaller for building local installers",
    )
    parser.add_argument("--skip-frontend", action="store_true")
    parser.add_argument("--skip-native", action="store_true")
    args = parser.parse_args()

    python = setup_backend(args.with_packaging)
    if not args.skip_frontend:
        setup_frontend()
    if not args.skip_native:
        setup_native()

    print("\nSetup complete.")
    print("Start the desktop app in dev mode:  cd apps/desktop && npm run tauri dev")
    print(f"Run all checks:                     {python.relative_to(ROOT)} scripts/debug_all.py")
    print("Build local installers:             python scripts/package_local.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
