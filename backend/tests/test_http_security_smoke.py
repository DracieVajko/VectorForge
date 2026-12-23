"""Tests for the loopback dynamic HTTP security smoke script."""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import time
from pathlib import Path
from types import ModuleType

import pytest
import uvicorn

from app.config import SidecarConfig
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "tools" / "http_security_smoke.py"
TOKEN = "http-smoke-test-token-0123456789"


def load_smoke() -> ModuleType:
    spec = importlib.util.spec_from_file_location("http_security_smoke", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TestSmokeHelpers:
    def test_status_line_parses_code(self) -> None:
        smoke = load_smoke()
        assert smoke.status_line(b"HTTP/1.1 413 Payload Too Large\r\n") == (
            413,
            "HTTP/1.1 413 Payload Too Large",
        )
        assert smoke.status_line(b"garbage")[0] == 0


def test_run_checks_against_real_isolated_sidecar(tmp_path) -> None:
    smoke = load_smoke()
    config = SidecarConfig(
        session_token=TOKEN,
        models_dir=str(tmp_path / "models"),
        projects_dir=str(tmp_path / "projects"),
        jobs_dir=str(tmp_path / "jobs"),
        datasets_dir=str(tmp_path / "datasets"),
        catalog_path="",
    )
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(config),
            host="127.0.0.1",
            port=port,
            log_level="critical",
            access_log=False,
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("isolated sidecar did not start")

        results = smoke.run_checks(f"http://127.0.0.1:{port}", TOKEN)
        failed = [result for result in results if not result.ok]
        assert not failed, failed
        assert len(results) >= 17
    finally:
        server.should_exit = True
        thread.join(5)
