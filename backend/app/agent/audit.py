"""Append-only audit log of every action an agent takes that changes something."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.agent.secrets import redact

AUDIT_FILE = "agent-audit.log"


def audit(data_dir: Path, tool: str, arguments: dict[str, Any], result: str) -> None:
    entry = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "tool": tool,
        "arguments": redact(arguments),
        "result": result[:500],
    }
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        with (data_dir / AUDIT_FILE).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
