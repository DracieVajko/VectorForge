# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the VectorForge sidecar executable.

Build (from ``backend/``)::

    python -m PyInstaller --noconfirm vectorforge-sidecar.spec

The result is ``dist/vectorforge-sidecar[.exe]``: a single console executable
containing the FastAPI app and its dependencies. The native geometry CLI is
not embedded; it ships as a sibling executable and is found next to this one
(``app/engines/vectorize.py``) or through ``VECTORFORGE_CLI``.
"""

import importlib.util

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules("uvicorn")
# The agent interface (``vectorforge-sidecar agent ...``) is imported lazily,
# and the MCP SDK loads parts of itself by name.
hiddenimports += collect_submodules("app.agent") + collect_submodules(
    "mcp", filter=lambda name: not name.startswith("mcp.cli")  # dev CLI, needs typer
)

# uvicorn imports its event loop and HTTP implementations by name at runtime;
# include the accelerated ones only when they are installed.
for optional in ("httptools", "uvloop", "websockets", "watchfiles"):
    if importlib.util.find_spec(optional) is not None:
        hiddenimports.append(optional)

a = Analysis(
    ["sidecar_entry.py"],
    pathex=[],
    binaries=[],
    # The agent skill that ``agent integrate`` installs for Claude Code / OpenCode.
    datas=[("../skills/vectorforge/SKILL.md", "skills/vectorforge")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "ruff", "mypy"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="vectorforge-sidecar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
