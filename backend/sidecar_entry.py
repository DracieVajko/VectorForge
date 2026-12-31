"""Entry point of the frozen VectorForge sidecar executable.

PyInstaller builds this file into ``vectorforge-sidecar``. The Tauri shell
starts that executable with a free loopback port and a per-session token in
the environment (``VECTORFORGE_PORT``, ``VECTORFORGE_SESSION_TOKEN``), exactly
like the development command ``python -m uvicorn --factory app.main:create_app``.

Running it from a source checkout works too::

    python sidecar_entry.py

The same executable is the agent entry point (AGENTS.md)::

    vectorforge-sidecar agent doctor|setup|providers|integrate|mcp

When it serves the API it writes the ``agent.json`` discovery file into the
data directory (user-only) so agents can find it; set
``VECTORFORGE_AGENT_DISCOVERY=0`` to skip that.
"""

from __future__ import annotations

import multiprocessing
import sys


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "agent":
        from app.agent.cli import main as agent_main

        return agent_main(args[1:])

    import os
    from pathlib import Path

    import uvicorn

    from app import __version__
    from app.agent.discovery import remove_discovery, write_discovery
    from app.config import SidecarConfig
    from app.main import create_app

    config = SidecarConfig.from_env()
    application = create_app(config)
    data_dir = Path(config.resolved_data_dir)
    discovery = os.environ.get("VECTORFORGE_AGENT_DISCOVERY", "1") != "0"
    if discovery:
        write_discovery(
            data_dir,
            host=config.host,
            port=config.port,
            token=config.session_token,
            version=__version__,
        )
    try:
        uvicorn.run(
            application,
            host=config.host,
            port=config.port,
            log_level="warning",
            access_log=False,
        )
    finally:
        if discovery:
            remove_discovery(data_dir)
    return 0


if __name__ == "__main__":
    # PyInstaller's onefile bootloader re-executes the program; freeze_support
    # keeps that safe if anything ever starts a process pool.
    multiprocessing.freeze_support()
    sys.exit(main())
