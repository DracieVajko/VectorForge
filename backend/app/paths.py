"""Central resolution of runtime paths and external tools.

Everything the sidecar creates (temporary uploads, logs, models, projects)
lives under one application data directory. The desktop shell sets
``VECTORFORGE_USER_DATA_DIR`` to its Tauri app-data path; a plain Python run
uses the platform default. Users should never have to create directories or
edit PATH by hand.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "VectorForge"
TESSERACT_ENV = "VECTORFORGE_TESSERACT"


def user_data_dir() -> Path:
    override = os.environ.get("VECTORFORGE_USER_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / APP_DIR_NAME


def app_subdir(name: str) -> Path:
    path = user_data_dir() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def temp_dir() -> Path:
    override = os.environ.get("VECTORFORGE_TEMP_DIR")
    if override:
        path = Path(override).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path
    return app_subdir("temp")


def logs_dir() -> Path:
    return app_subdir("logs")


def models_dir() -> Path:
    return app_subdir("models")


def projects_dir() -> Path:
    return app_subdir("projects")


def system_environment() -> dict[str, str]:
    """Environment for programs that are not part of this application.

    PyInstaller points the library search path at its own unpacked folder. A
    system program that loads libraries from there can crash, so the original
    value is restored.
    """
    environment = dict(os.environ)
    if getattr(sys, "frozen", False):
        for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            original = environment.pop(f"{name}_ORIG", None)
            environment.pop(name, None)
            if original:
                environment[name] = original
    return environment


def _tesseract_candidates() -> tuple[str, ...]:
    return (
        "tesseract",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        "/opt/homebrew/bin/tesseract",
        "/usr/local/bin/tesseract",
        "/usr/bin/tesseract",
    )


def find_tesseract() -> str | None:
    """Resolve the OCR executable without requiring a modified PATH."""
    override = os.environ.get(TESSERACT_ENV)
    if override:
        return override if shutil.which(override) or Path(override).is_file() else None
    for candidate in _tesseract_candidates():
        if shutil.which(candidate) or Path(candidate).is_file():
            return candidate
    return None
