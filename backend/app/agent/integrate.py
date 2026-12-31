"""Register the MCP server in installed agent harnesses.

Without ``write`` only the snippet is shown. With ``write`` the config file is
backed up (``.bak-vectorforge-<time>``) and merged: other entries are kept.
``remove`` takes the entry (and the installed skill) out again.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SERVER = "vectorforge"
TARGETS = ("claude-desktop", "claude-code", "codex", "opencode", "cursor", "windsurf")


class IntegrateError(ValueError):
    pass


def mcp_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "agent", "mcp"]
    entry = Path(__file__).resolve().parents[2] / "sidecar_entry.py"
    return [sys.executable, str(entry), "agent", "mcp"]


def skill_source() -> Path | None:
    base = getattr(sys, "_MEIPASS", None)
    candidates = [Path(base) / "skills" / SERVER / "SKILL.md"] if base else []
    candidates.append(Path(__file__).resolve().parents[3] / "skills" / SERVER / "SKILL.md")
    return next((c for c in candidates if c.is_file()), None)


def _home() -> Path:
    return Path.home()


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA") or _home() / "AppData" / "Roaming")


@dataclass(frozen=True)
class Target:
    name: str
    config: Path
    kind: str  # "mcpServers" | "opencode" | "codex"
    skill_dir: Path | None = None
    detect: Path | None = None  # folder whose presence means "installed"

    @property
    def installed(self) -> bool:
        return (self.detect or self.config.parent).is_dir()


def targets() -> dict[str, Target]:
    home = _home()
    if os.name == "nt":
        desktop = _appdata() / "Claude" / "claude_desktop_config.json"
    elif sys.platform == "darwin":
        desktop = home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    else:
        desktop = home / ".config" / "Claude" / "claude_desktop_config.json"
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return {
        "claude-desktop": Target("claude-desktop", desktop, "mcpServers"),
        "claude-code": Target("claude-code", home / ".claude.json", "mcpServers",
                              home / ".claude" / "skills" / SERVER, home / ".claude"),
        "codex": Target("codex", home / ".codex" / "config.toml", "codex"),
        "opencode": Target("opencode", xdg / "opencode" / "opencode.json", "opencode",
                           xdg / "opencode" / "skills" / SERVER),
        "cursor": Target("cursor", home / ".cursor" / "mcp.json", "mcpServers"),
        "windsurf": Target("windsurf", home / ".codeium" / "windsurf" / "mcp_config.json",
                           "mcpServers"),
    }


def _entry(kind: str, command: list[str]) -> Any:
    if kind == "opencode":
        return {"type": "local", "command": command, "enabled": True}
    return {"command": command[0], "args": command[1:]}


def _toml_block(command: list[str]) -> str:
    return (
        f"[mcp_servers.{SERVER}]\n"
        f"command = {json.dumps(command[0])}\n"
        f"args = {json.dumps(command[1:])}\n"
    )


def snippet(target: Target, command: list[str]) -> str:
    if target.kind == "codex":
        return _toml_block(command)
    key = "mcp" if target.kind == "opencode" else "mcpServers"
    return json.dumps({key: {SERVER: _entry(target.kind, command)}}, indent=2)


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    backup = path.with_name(f"{path.name}.bak-{SERVER}-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(path, backup)
    return backup


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists() or not path.read_text(encoding="utf-8").strip():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise IntegrateError(f"{path} is not valid JSON; not touching it ({exc})") from None
    if not isinstance(data, dict):
        raise IntegrateError(f"{path} is not a JSON object; not touching it")
    return data


def _strip_toml_block(text: str) -> str:
    out: list[str] = []
    skipping = False
    header = f"[mcp_servers.{SERVER}]"
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("["):
            skipping = stripped == header or stripped.startswith(f"[mcp_servers.{SERVER}.")
        if not skipping:
            out.append(line)
    return "".join(out)


def apply(target: Target, command: list[str], *, remove: bool = False) -> dict[str, Any]:
    path = target.config
    result: dict[str, Any] = {"target": target.name, "config": str(path)}
    if target.kind == "codex":
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise IntegrateError(f"{path} is not valid TOML; not touching it ({exc})") from None
        new = _strip_toml_block(text)
        if not remove:
            new = new.rstrip("\n") + ("\n\n" if new.strip() else "") + _toml_block(command)
        tomllib.loads(new)
        changed = new != text
        if changed:
            result["backup"] = str(_backup(path)) if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(new, encoding="utf-8")
    else:
        data = _read_json(path)
        key = "mcp" if target.kind == "opencode" else "mcpServers"
        servers = data.get(key)
        if servers is None:
            servers = {}
        if not isinstance(servers, dict):
            raise IntegrateError(f"{path}: '{key}' is not an object; not touching it")
        before = json.dumps(servers, sort_keys=True)
        if remove:
            servers.pop(SERVER, None)
        else:
            servers[SERVER] = _entry(target.kind, command)
        changed = json.dumps(servers, sort_keys=True) != before
        if changed:
            if servers or key in data:
                data[key] = servers
            result["backup"] = str(_backup(path)) if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp-" + SERVER)
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, path)
    result["changed"] = changed
    result["action"] = "removed" if remove else "registered"
    if target.skill_dir is not None:
        skill = skill_source()
        dest = target.skill_dir / "SKILL.md"
        if remove:
            if dest.exists():
                dest.unlink()
                try:
                    target.skill_dir.rmdir()
                except OSError:
                    pass
                result["skill_removed"] = str(dest)
        elif skill is not None:
            target.skill_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(skill, dest)
            result["skill"] = str(dest)
    return result


def integrate(
    which: str = "all", *, write: bool = False, remove: bool = False
) -> dict[str, Any]:
    known = targets()
    if which == "all":
        chosen = [t for t in known.values() if t.installed]
    elif which in known:
        chosen = [known[which]]
    else:
        raise IntegrateError(f"unknown target {which!r}; use one of {', '.join(TARGETS)} or all")
    command = mcp_command()
    results = []
    for target in chosen:
        if write or remove:
            results.append(apply(target, command, remove=remove))
        else:
            results.append({"target": target.name, "config": str(target.config),
                            "installed": target.installed, "snippet": snippet(target, command)})
    return {"ok": True, "write": write or remove, "targets": results,
            "skipped": [t.name for t in known.values() if t not in chosen]}


def status() -> dict[str, bool]:
    """Which harnesses already list the server."""
    found: dict[str, bool] = {}
    for name, target in targets().items():
        try:
            text = target.config.read_text(encoding="utf-8")
        except OSError:
            found[name] = False
            continue
        if target.kind == "codex":
            found[name] = f"[mcp_servers.{SERVER}]" in text
        else:
            try:
                data = json.loads(text)
            except ValueError:
                found[name] = False
                continue
            key = "mcp" if target.kind == "opencode" else "mcpServers"
            found[name] = isinstance(data.get(key), dict) and SERVER in data[key]
    return found
