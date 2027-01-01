"""API providers the agent can configure (OpenAI-compatible endpoints).

The store ``<data>/agent-providers.json`` keeps only *where* a key lives: the
name of an environment variable (``key_env``) or a file path (``key_file``).
``--ask`` reads the key in a prompt the app owns and saves it to
``<data>/provider-keys/<name>.key`` (user-only). A key value is never a CLI
argument, never printed and never returned by a tool.
"""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.agent.files import restrict_to_user, write_private
from app.agent.secrets import remember_secret
from app.providers.openai_compatible import OpenAICompatibleProvider, Transport

STORE_FILE = "agent-providers.json"
KEYS_DIR = "provider-keys"
NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}$")
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,100}$")


class ProviderConfigError(ValueError):
    pass


def _store(data_dir: Path) -> Path:
    return data_dir / STORE_FILE


def load(data_dir: Path) -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads(_store(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}


def _save(data_dir: Path, providers: dict[str, dict[str, Any]]) -> None:
    write_private(_store(data_dir), json.dumps(providers, indent=2, sort_keys=True))


def read_key(entry: dict[str, Any]) -> str | None:
    """The key value, for the HTTP call only. Never returned to a caller."""
    value: str | None = None
    if entry.get("key_env"):
        value = os.environ.get(str(entry["key_env"])) or None
    elif entry.get("key_file"):
        try:
            value = Path(str(entry["key_file"])).read_text(encoding="utf-8").strip() or None
        except OSError:
            value = None
    if value:
        remember_secret(value)
    return value


def public_view(name: str, entry: dict[str, Any]) -> dict[str, Any]:
    """What may be shown: references and whether a key is present, no values."""
    return {
        "name": name,
        "base_url": entry.get("base_url", ""),
        "model": entry.get("model", ""),
        "key_env": entry.get("key_env"),
        "key_file": entry.get("key_file"),
        "has_key": read_key(entry) is not None,
    }


def list_providers(data_dir: Path) -> list[dict[str, Any]]:
    return [public_view(n, e) for n, e in sorted(load(data_dir).items())]


def _check_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ProviderConfigError("base_url must be an http(s) URL")
    loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme == "http" and not loopback:
        raise ProviderConfigError("a remote provider must use https (keys would travel in clear)")
    return base_url.rstrip("/")


def ask_key(data_dir: Path, name: str) -> Path:
    """Prompt for the key in a window/terminal the app owns, store it user-only."""
    path = data_dir / KEYS_DIR / f"{name}.key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.stdin is not None and sys.stdin.isatty():
        value = getpass.getpass(f"API key for {name} (input hidden): ").strip()
        if not value:
            raise ProviderConfigError("no key entered")
        write_private(path, value)
        return path
    if os.name == "nt":
        # A separate console window reads the key; it writes the file itself,
        # so the value never passes through this process's stdout or an agent.
        script = (
            "$s = Read-Host -AsSecureString 'API key for {name} (input hidden)';"
            "$b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s);"
            "$v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b);"
            "[IO.File]::WriteAllText($env:VF_KEY_PATH, $v)"
        ).replace("{name}", name)
        env = dict(os.environ, VF_KEY_PATH=str(path))
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            env=env,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            timeout=600,
        )
        if not path.is_file() or not path.read_text(encoding="utf-8").strip():
            raise ProviderConfigError("no key entered")
        restrict_to_user(path)
        return path
    raise ProviderConfigError(
        "--ask needs a terminal; use --key-env VAR or --key-file PATH instead"
    )


def set_provider(
    data_dir: Path,
    name: str,
    *,
    base_url: str,
    model: str = "",
    key_env: str | None = None,
    key_file: str | None = None,
    ask: bool = False,
) -> dict[str, Any]:
    if not NAME.match(name):
        raise ProviderConfigError("provider name: lowercase letters, digits, . _ - only")
    if sum(bool(x) for x in (key_env, key_file, ask)) > 1:
        raise ProviderConfigError("use only one of --key-env, --key-file, --ask")
    if key_env and not ENV_NAME.match(key_env):
        raise ProviderConfigError("--key-env takes the NAME of an environment variable")
    entry: dict[str, Any] = {"base_url": _check_url(base_url), "model": model}
    if key_env:
        entry["key_env"] = key_env
    elif key_file:
        file_path = Path(key_file).expanduser().resolve()
        if not file_path.is_file():
            raise ProviderConfigError("--key-file does not exist")
        entry["key_file"] = str(file_path)
    elif ask:
        entry["key_file"] = str(ask_key(data_dir, name))
    providers = load(data_dir)
    providers[name] = entry
    _save(data_dir, providers)
    return public_view(name, entry)


def remove_provider(data_dir: Path, name: str) -> bool:
    providers = load(data_dir)
    entry = providers.pop(name, None)
    if entry is None:
        return False
    _save(data_dir, providers)
    stored = data_dir / KEYS_DIR / f"{name}.key"
    if entry.get("key_file") == str(stored):
        stored.unlink(missing_ok=True)
    return True


def test_provider(
    data_dir: Path, name: str, transport: Transport | None = None
) -> dict[str, Any]:
    entry = load(data_dir).get(name)
    if entry is None:
        raise ProviderConfigError(f"unknown provider {name!r}")
    provider = OpenAICompatibleProvider(
        name, entry["base_url"], transport=transport, api_key=read_key(entry)
    )
    result = asyncio.run(provider.health())
    out = {"name": name, "available": bool(result.get("available"))}
    if result.get("error"):
        out["error"] = str(result["error"])
    return out
