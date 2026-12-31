"""Small helpers for files that only the current user may read."""

from __future__ import annotations

import getpass
import os
import subprocess
from pathlib import Path


def restrict_to_user(path: Path) -> None:
    """Best effort: make ``path`` readable and writable by its owner only."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if os.name == "nt":
        # A bare user name can resolve to a same-named computer account;
        # DOMAIN\\user names exactly this user.
        name = os.environ.get("USERNAME") or getpass.getuser()
        domain = os.environ.get("USERDOMAIN")
        user = f"{domain}\\{name}" if domain else name
        try:
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def write_private(path: Path, text: str) -> None:
    """Write ``text`` to a new file that only the owner can read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    restrict_to_user(tmp)
    os.replace(tmp, path)
