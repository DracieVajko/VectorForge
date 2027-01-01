"""HTTP client for the sidecar, found by ``agent.json`` or started privately."""

from __future__ import annotations

import atexit
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.agent.discovery import read_discovery
from app.agent.secrets import remember_secret


class BackendError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Backend(Protocol):
    """What the tools need; tests pass a fake."""

    def request(
        self, method: str, path: str, body: Any = None, *, raw: bool = False
    ) -> Any: ...


@dataclass
class HttpBackend:
    base_url: str
    token: str
    timeout: float = 120.0

    def __post_init__(self) -> None:
        remember_secret(self.token)
        # Loopback only: never route the session token through a proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, method: str, path: str, body: Any = None, *, raw: bool = False) -> Any:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:1000]
            try:
                parsed = json.loads(detail)
                detail = str(parsed.get("detail") or parsed.get("message") or parsed)
            except ValueError:
                pass
            raise BackendError(exc.code, f"HTTP {exc.code}: {detail}") from None
        except OSError as exc:
            raise BackendError(0, f"the VectorForge engine is not reachable: {exc}") from None
        if raw:
            return payload
        if not payload:
            return None
        return json.loads(payload)

    def healthy(self) -> bool:
        try:
            req = urllib.request.Request(self.base_url + "/health")
            with self._opener.open(req, timeout=3) as response:
                return response.status == 200
        except OSError:
            return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sidecar_command() -> list[str]:
    """How to start the engine: the frozen sidecar itself, or the source entry."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    entry = Path(__file__).resolve().parents[2] / "sidecar_entry.py"
    return [sys.executable, str(entry)]


def find_running(data_dir: Path) -> HttpBackend | None:
    found = read_discovery(data_dir)
    if found is None:
        return None
    try:
        token = found.token()
    except OSError:
        return None
    backend = HttpBackend(found.base_url, token)
    return backend if backend.healthy() else None


def start_private(data_dir: Path, timeout: float = 60.0) -> HttpBackend:
    """Start an engine only this process knows the token of; stop it at exit."""
    port = _free_port()
    token = secrets.token_urlsafe(32)
    env = dict(os.environ)
    env.update(
        VECTORFORGE_USER_DATA_DIR=str(data_dir),
        VECTORFORGE_HOST="127.0.0.1",
        VECTORFORGE_PORT=str(port),
        VECTORFORGE_SESSION_TOKEN=token,
        # A private engine must not replace the desktop app's discovery file.
        VECTORFORGE_AGENT_DISCOVERY="0",
    )
    log = (data_dir / "logs")
    log.mkdir(parents=True, exist_ok=True)
    out = (log / "agent-sidecar.log").open("ab")
    process = subprocess.Popen(
        sidecar_command(),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=out,
        stderr=out,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    atexit.register(_stop, process)
    backend = HttpBackend(f"http://127.0.0.1:{port}", token)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise BackendError(0, f"the engine exited early; see {log / 'agent-sidecar.log'}")
        if backend.healthy():
            return backend
        time.sleep(0.25)
    _stop(process)
    raise BackendError(0, "the engine did not start in time")


def _stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def connect(data_dir: Path, *, start: bool = True) -> HttpBackend:
    running = find_running(data_dir)
    if running is not None:
        return running
    if not start:
        raise BackendError(0, "VectorForge is not running (no live agent.json)")
    return start_private(data_dir)


class LazyBackend:
    """Connects on the first request, so the MCP server starts instantly."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._backend: HttpBackend | None = None

    def request(self, method: str, path: str, body: Any = None, *, raw: bool = False) -> Any:
        if self._backend is None or not self._backend.healthy():
            self._backend = connect(self.data_dir)
        return self._backend.request(method, path, body, raw=raw)
