"""The ``agent.json`` discovery file.

The sidecar writes ``<data>/agent.json`` (``{port, host, token_file, pid,
version}``) and ``<data>/agent.token`` when it starts, both readable only by
the user, and removes them when it stops. The agent CLI and the MCP server
read them to reach the running app. The token itself is never put into
``agent.json``, printed or returned by a tool.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.files import write_private

AGENT_FILE = "agent.json"
TOKEN_FILE = "agent.token"


@dataclass(frozen=True)
class Discovery:
    host: str
    port: int
    token_file: Path
    pid: int
    version: str

    def token(self) -> str:
        return self.token_file.read_text(encoding="utf-8").strip()

    @property
    def base_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"


def write_discovery(data_dir: Path, *, host: str, port: int, token: str, version: str) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    token_path = data_dir / TOKEN_FILE
    write_private(token_path, token)
    info: dict[str, Any] = {
        "host": host,
        "port": port,
        "token_file": str(token_path),
        "pid": os.getpid(),
        "version": version,
    }
    path = data_dir / AGENT_FILE
    write_private(path, json.dumps(info, indent=2))
    return path


def remove_discovery(data_dir: Path) -> None:
    """Remove the files, but only when they belong to this process."""
    found = read_discovery(data_dir)
    if found is not None and found.pid != os.getpid():
        return
    for name in (AGENT_FILE, TOKEN_FILE):
        try:
            (data_dir / name).unlink()
        except OSError:
            pass


def read_discovery(data_dir: Path) -> Discovery | None:
    try:
        raw = json.loads((data_dir / AGENT_FILE).read_text(encoding="utf-8"))
        return Discovery(
            host=str(raw.get("host", "127.0.0.1")),
            port=int(raw["port"]),
            token_file=Path(str(raw["token_file"])),
            pid=int(raw.get("pid", 0)),
            version=str(raw.get("version", "")),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
