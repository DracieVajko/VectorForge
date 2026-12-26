"""Settings file: validation, persistence and what the sidecar enforces."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import SidecarConfig
from app.logs import prune_logs
from app.main import create_app
from app.net import (
    NetworkError,
    OfflineModeError,
    ensure_online,
    ensure_public_https,
    set_offline_policy,
)
from app.settings import SETTINGS_FILE, EngineSettings, SettingsStore, StoredSettings

TOKEN = "test-session-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PIXEL = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def reset_policy():
    yield
    set_offline_policy(lambda: False)


def make_client(tmp_path: Path) -> TestClient:
    config = SidecarConfig(
        session_token=TOKEN,
        data_dir=str(tmp_path),
        jobs_dir=str(tmp_path / "jobs"),
        datasets_dir=str(tmp_path / "datasets"),
        projects_dir=str(tmp_path / "projects"),
        models_dir=str(tmp_path / "models"),
    )
    return TestClient(create_app(config), base_url="http://127.0.0.1")


def save(client: TestClient, **engine) -> None:
    body = {"revision": 1, "engine": engine, "ui": {"general.theme": "dark"}}
    assert client.put("/api/v1/settings", headers=AUTH, json=body).status_code == 200


class TestStore:
    def test_values_survive_a_restart(self, tmp_path) -> None:
        SettingsStore(tmp_path / SETTINGS_FILE).save(
            StoredSettings(revision=5, engine=EngineSettings(offline=True), ui={"a": 1})
        )
        again = SettingsStore(tmp_path / SETTINGS_FILE).current
        assert again.engine.offline is True
        assert again.revision == 5
        assert again.ui == {"a": 1}

    def test_unreadable_file_stays_offline(self, tmp_path) -> None:
        (tmp_path / SETTINGS_FILE).write_text("{broken", encoding="utf-8")
        assert SettingsStore(tmp_path / SETTINGS_FILE).engine.offline is True

    def test_new_user_starts_with_defaults(self, tmp_path) -> None:
        assert SettingsStore(tmp_path / SETTINGS_FILE).current == StoredSettings()


class TestApi:
    def test_round_trip(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            save(client, job_retries=3)
            body = client.get("/api/v1/settings", headers=AUTH).json()
        assert body["engine"]["job_retries"] == 3
        assert body["ui"] == {"general.theme": "dark"}

    @pytest.mark.parametrize(
        "engine",
        [{"job_retries": 99}, {"parallel_jobs": 0}, {"log_retention_days": 0},
         {"ocr_min_confidence": 2}],
    )
    def test_out_of_range_values_are_refused(self, tmp_path, engine) -> None:
        with make_client(tmp_path) as client:
            response = client.put("/api/v1/settings", headers=AUTH, json={"engine": engine})
        assert response.status_code == 422

    def test_too_many_interface_values_are_refused(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            response = client.put(
                "/api/v1/settings", headers=AUTH, json={"ui": {str(i): i for i in range(200)}}
            )
        assert response.status_code == 422


class TestEnforcement:
    def test_ocr_switched_off_is_refused_by_the_engine(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            save(client, ocr_enabled=False)
            for path, extra in (
                ("/api/v1/ocr", {}),
                ("/api/v1/reconstruct", {"mode": "color", "ocr_text": True}),
            ):
                response = client.post(path, headers=AUTH, json={"image": PIXEL, **extra})
                assert response.status_code == 403
                assert response.json()["code"] == "ocr_disabled"

    def test_offline_mode_blocks_connections_but_not_this_computer(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            save(client, offline=True)
            with pytest.raises(OfflineModeError):
                ensure_online("https://example.com/model.bin")
            ensure_online("http://127.0.0.1:11434/v1")
            save(client, offline=False)
            ensure_online("https://example.com/model.bin")

    def test_old_logs_are_deleted(self, tmp_path) -> None:
        logs = tmp_path / "logs"
        logs.mkdir()
        old, new = logs / "engine-2020-01-01.log", logs / "engine-now.log"
        for path in (old, new):
            path.write_text("x", encoding="utf-8")
        ten_days_ago = time.time() - 10 * 86_400
        os.utime(old, (ten_days_ago, ten_days_ago))
        assert prune_logs(logs, 11) == []
        assert prune_logs(logs, 9) == [old.name]
        assert new.exists()

    def test_request_log_is_opt_in_and_holds_no_token(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            client.get("/api/v1/engines", headers=AUTH)
            assert not list((tmp_path / "logs").glob("engine-*.log"))
            save(client, request_log=True)
            client.get("/api/v1/engines", headers=AUTH)
        text = next((tmp_path / "logs").glob("engine-*.log")).read_text(encoding="utf-8")
        assert "GET /api/v1/engines -> 200" in text
        assert TOKEN not in text


class TestDownloadAddresses:
    @pytest.mark.parametrize(
        ("url", "address"),
        [
            ("http://models.example/a", "93.184.216.34"),
            ("file:///etc/passwd", "93.184.216.34"),
            ("https://user:pw@models.example/a", "93.184.216.34"),
            ("https://models.example/a", "127.0.0.1"),
            ("https://models.example/a", "10.0.0.5"),
            ("https://models.example/a", "169.254.169.254"),
            ("https://models.example/a", "::1"),
            ("https://models.example/a", "fe80::1%eth0"),
        ],
    )
    def test_private_or_plain_addresses_are_refused(self, url, address) -> None:
        with pytest.raises(NetworkError):
            ensure_public_https(url, lambda _host, _port: [address])

    def test_public_https_is_allowed(self) -> None:
        ensure_public_https("https://models.example/a", lambda _host, _port: ["93.184.216.34"])

    def test_redirect_to_a_private_host_is_refused(self) -> None:
        import urllib.request

        from app.net import _GuardedRedirects

        request = urllib.request.Request("https://models.example/a")
        with pytest.raises(NetworkError):
            _GuardedRedirects().redirect_request(
                request, None, 302, "Found", {}, "http://127.0.0.1/a"
            )


class TestLocalRequests:
    def test_foreign_host_name_is_refused(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            response = client.get("/health", headers={"Host": "attacker.example:8765"})
        assert response.status_code == 403

    @pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:1", "[::1]:8765"])
    def test_loopback_names_are_accepted(self, tmp_path, host) -> None:
        with make_client(tmp_path) as client:
            assert client.get("/health", headers={"Host": host}).status_code == 200

    def test_foreign_origin_is_refused_even_with_the_token(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            response = client.get(
                "/api/v1/engines", headers={**AUTH, "Origin": "https://attacker.example"}
            )
        assert response.status_code == 403

    def test_body_without_a_declared_size_is_stopped(self, tmp_path, monkeypatch) -> None:
        from app import main

        monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 1000)

        def chunks():
            for _ in range(10):
                yield b"x" * 500

        with make_client(tmp_path) as client:
            response = client.post("/api/v1/reconstruct", headers=AUTH, content=chunks())
        assert response.status_code == 413
        assert response.json()["code"] == "too_large"
