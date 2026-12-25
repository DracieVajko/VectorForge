"""Build VectorForge installers for the current operating system.

Usage (from the repository root, after ``python scripts/setup_dev.py
--with-packaging``)::

    python scripts/package_local.py

Builds the frozen Python sidecar (PyInstaller), builds the native geometry
CLI (Rust release), stages both for Tauri's ``externalBin`` naming, smoke-tests
the sidecar and runs ``npm run tauri build`` with the bundle config. The
installers land under ``apps/desktop/src-tauri/target/release/bundle/``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DESKTOP = ROOT / "apps" / "desktop"
NATIVE = ROOT / "native"
TAURI = DESKTOP / "src-tauri"
BINARIES = TAURI / "binaries"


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


def host_triple(rustc: str) -> str:
    result = subprocess.run(
        [rustc, "-vV"], capture_output=True, text=True, check=False
    )
    for line in result.stdout.splitlines():
        if line.startswith("host: "):
            return line.split(": ", 1)[1].strip()
    raise SystemExit("Could not read the Rust host target triple from `rustc -vV`.")


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    if sys.platform not in {"win32", "darwin", "linux"}:
        raise SystemExit(
            "Local installer builds are supported on Windows, macOS and Linux, "
            f"not {sys.platform}."
        )

    python = venv_python()
    if not python.exists():
        raise SystemExit(
            "backend/.venv is missing. Run `python scripts/setup_dev.py --with-packaging` first."
        )
    missing = [
        name for name in ("cargo", "rustc", "npm.cmd" if os.name == "nt" else "npm")
        if shutil.which(name) is None
    ]
    if missing:
        raise SystemExit("Missing required tools on PATH: " + ", ".join(missing))
    probe = subprocess.run(
        [str(python), "-m", "PyInstaller", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        raise SystemExit(
            "PyInstaller is not installed in backend/.venv. "
            "Run `python scripts/setup_dev.py --with-packaging` first."
        )

    run([str(python), "-m", "PyInstaller", "--noconfirm", "vectorforge-sidecar.spec"], BACKEND)
    run([shutil.which("cargo") or "cargo", "build", "--release", "-p", "vectorforge-cli"], NATIVE)

    ext = ".exe" if os.name == "nt" else ""
    triple = host_triple(shutil.which("rustc") or "rustc")
    sidecar = BACKEND / "dist" / f"vectorforge-sidecar{ext}"
    cli = NATIVE / "target" / "release" / f"vectorforge{ext}"
    for artifact in (sidecar, cli):
        if not artifact.is_file():
            raise SystemExit(f"Expected build artifact is missing: {artifact}")

    BINARIES.mkdir(parents=True, exist_ok=True)
    staged_sidecar = BINARIES / f"vectorforge-sidecar-{triple}{ext}"
    staged_cli = BINARIES / f"vectorforge-{triple}{ext}"
    shutil.copy2(sidecar, staged_sidecar)
    shutil.copy2(cli, staged_cli)
    print(f"\nStaged {staged_sidecar.relative_to(ROOT)} and {staged_cli.relative_to(ROOT)} for {triple}")

    with tempfile.TemporaryDirectory(prefix="vectorforge-smoke-") as directory:
        smoke_dir = Path(directory)
        smoke_sidecar = smoke_dir / f"vectorforge-sidecar{ext}"
        shutil.copy2(sidecar, smoke_sidecar)
        shutil.copy2(cli, smoke_dir / f"vectorforge{ext}")
        run(
            [
                str(python),
                str(ROOT / "scripts" / "tools" / "smoke_sidecar.py"),
                str(smoke_sidecar),
            ],
            ROOT,
        )

    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or "npm"
    run(
        [npm, "run", "tauri", "build", "--", "--config", "src-tauri/tauri.bundle.conf.json"],
        DESKTOP,
    )
    print(f"\nInstallers are under {TAURI / 'target' / 'release' / 'bundle'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
