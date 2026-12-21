"""Entry point of the frozen VectorForge sidecar executable.

PyInstaller builds this file into ``vectorforge-sidecar``. The Tauri shell
starts that executable with a free loopback port and a per-session token in
the environment (``VECTORFORGE_PORT``, ``VECTORFORGE_SESSION_TOKEN``), exactly
like the development command ``python -m uvicorn --factory app.main:create_app``.

Running it from a source checkout works too::

    python sidecar_entry.py
"""

from __future__ import annotations

import multiprocessing
import sys


def main() -> int:
    import uvicorn

    from app.config import SidecarConfig
    from app.main import create_app

    config = SidecarConfig.from_env()
    application = create_app(config)
    uvicorn.run(
        application,
        host=config.host,
        port=config.port,
        log_level="warning",
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    # PyInstaller's onefile bootloader re-executes the program; freeze_support
    # keeps that safe if anything ever starts a process pool.
    multiprocessing.freeze_support()
    sys.exit(main())
