"""Keep secrets out of every output: logs, tool results and CLI text."""

from __future__ import annotations

import re
from typing import Any

SECRET_NAMES = re.compile(r"(key|token|secret|password|authorization|credential)", re.IGNORECASE)
# Exact secret values seen in this process; any output passes through scrub().
_KNOWN: set[str] = set()


def remember_secret(value: str) -> None:
    if value and len(value) >= 6:
        _KNOWN.add(value)


def scrub(text: str) -> str:
    for value in _KNOWN:
        text = text.replace(value, "[redacted]")
    return text


def redact(value: Any) -> Any:
    """Copy of ``value`` where secret-looking fields are replaced."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            # References to where a key lives are fine; values are not.
            if SECRET_NAMES.search(name) and name not in ("key_env", "key_file", "has_key"):
                out[name] = "[redacted]"
            else:
                out[name] = redact(item)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return scrub(value)
    return value
