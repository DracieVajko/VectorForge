"""Frozen sidecar entry point wiring tests."""

from __future__ import annotations

import sidecar_entry
from app.config import SidecarConfig


def test_main_runs_uvicorn_with_configured_app(tmp_path, monkeypatch) -> None:
    config = SidecarConfig(
        session_token="sidecar-entry-test-token-0123456789",
        models_dir=str(tmp_path / "models"),
        projects_dir=str(tmp_path / "projects"),
        jobs_dir=str(tmp_path / "jobs"),
        datasets_dir=str(tmp_path / "datasets"),
    )
    monkeypatch.setattr(
        SidecarConfig, "from_env", classmethod(lambda cls: config)
    )
    captured: dict[str, object] = {}

    def fake_run(application, **kwargs) -> None:
        captured["application"] = application
        captured["kwargs"] = kwargs

    import uvicorn

    monkeypatch.setattr(uvicorn, "run", fake_run)
    assert sidecar_entry.main() == 0
    assert captured["application"] is not None
    assert captured["kwargs"] == {
        "host": "127.0.0.1",
        "port": 8765,
        "log_level": "warning",
        "access_log": False,
    }
