"""Default settings for a first run."""

from __future__ import annotations

from typing import Any


def write_default_settings(backend: Any) -> bool:
    """Save the defaults once (revision 0 means the file was never written)."""
    current = backend.request("GET", "/api/v1/settings")
    if int(current.get("revision", 0)) > 0:
        return False
    backend.request("PUT", "/api/v1/settings", current)
    return True
