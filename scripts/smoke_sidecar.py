"""Smoke-test a packaged VectorForge sidecar executable.

Usage::

    python scripts/smoke_sidecar.py path/to/vectorforge-sidecar[.exe]

Starts the executable exactly like the Tauri shell does (a free loopback port
and a per-session token in the environment), waits for ``/health``, checks that
the API rejects a request without a token, and reconstructs a tiny image to
prove that the frozen sidecar can find the native geometry CLI next to itself.

The geometry CLI must be a sibling of the sidecar executable (the layout Tauri
produces from ``externalBin``).
"""

from __future__ import annotations

import base64
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = "smoke-test-session-token-0123456789"

# 64x64 white PNG with a black circle: one primitive for the geometry core.
IMAGE = (
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAABCklEQVR4nOWZ2wrDIBBEx0P//5e3r4XSEneNOvG8FuaSMSVgiwg5g8xB"
    "5iBzkDnIHGQOMgeZg8xB5iBzXneIttZ+/TT806sNVPyT+5tRvm2IUFf0T6LsXi2Qjv5JFDKwPL1qOixPX1Rjh/QVTTZJn1Zmn/Q5"
    "fbZKn3Cx/5Rgt8ff63XMAm3i4+9yPGYB7wJt+vm57nvGAjuDzEHmIHOQOcgcdEKBWHQRGBd8z1jgCQVi+imKa47HLKC5I8Rlr5MW"
    "0KwRosele4G7O0SnfuYI3dch+pWT78AdHSKlmX+Jx3aIrFrpX2hUhyjoHH9H9pBbyofcEy8BmYPMQeYgc5A5yBxkDjIHmcPqAFXe"
    "OVVjYyOQq5YAAAAASUVORK5CYII="
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def request(
    port: int,
    path: str,
    *,
    token: str | None = None,
    payload: dict[str, object] | None = None,
) -> tuple[int, bytes]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_object = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, headers=headers
    )
    with urllib.request.urlopen(request_object, timeout=10) as response:
        return response.status, response.read()


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: smoke_sidecar.py path/to/vectorforge-sidecar")
    executable = Path(sys.argv[1]).resolve()
    if not executable.is_file():
        raise SystemExit(f"sidecar executable not found: {executable}")

    port = free_port()
    env = dict(
        os.environ,
        VECTORFORGE_HOST="127.0.0.1",
        VECTORFORGE_PORT=str(port),
        VECTORFORGE_SESSION_TOKEN=TOKEN,
    )
    # Prove the sibling lookup rather than an environment shortcut.
    env.pop("VECTORFORGE_CLI", None)

    process = subprocess.Popen(  # noqa: S603 - the executable is the artifact under test
        [str(executable)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # On POSIX the sidecar leads its own group, like the Tauri shell makes it,
        # so the whole PyInstaller tree can be terminated below.
        start_new_session=sys.platform != "win32",
    )
    try:
        deadline = time.time() + 90
        while True:
            try:
                status, body = request(port, "/health")
                break
            except OSError:
                if time.time() > deadline:
                    raise SystemExit("sidecar did not answer /health within 90 s") from None
                time.sleep(0.5)

        health = json.loads(body)
        if status != 200 or health.get("status") != "ok":
            raise SystemExit(f"unexpected /health response: {status} {health}")

        try:
            request(port, "/api/v1/engines")
        except urllib.error.HTTPError as exc:
            if exc.code != 401:
                raise SystemExit(f"expected 401 without a token, got {exc.code}") from exc
        else:
            raise SystemExit("the API accepted a request without a token")

        status, _ = request(port, "/api/v1/engines", token=TOKEN)
        if status != 200:
            raise SystemExit(f"/api/v1/engines returned {status}")

        status, body = request(
            port,
            "/api/v1/reconstruct",
            token=TOKEN,
            payload={"image": "data:image/png;base64," + IMAGE, "mode": "mono"},
        )
        result = json.loads(body)
        if status != 200 or result.get("summary", {}).get("total", 0) < 1:
            raise SystemExit(f"reconstruction failed: {status} {result}")
        if "<svg" not in result.get("svg", ""):
            raise SystemExit("reconstruction returned no SVG")

        print(
            f"sidecar smoke test passed on port {port}: health ok, auth enforced, "
            f"reconstruct {result['summary']}"
        )
    finally:
        # A PyInstaller onefile executable is a bootloader plus a worker; kill
        # the whole tree, not just the process we spawned.
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
