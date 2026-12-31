"""Remove temporary files: only the allowlist, never user data, never links."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import SidecarConfig
from app.main import create_app
from app.tempclean import STALE_SECONDS, clean, measure, purge_stale


def _write(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def _age(path: Path, seconds: float) -> None:
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    _write(data / "temp" / "vectorforge-abc" / "input.bin", 100)
    _write(data / "temp" / "vectorforge-curved-1.png", 50)
    _write(data / "updates" / "VectorForge-setup.exe", 200)
    _write(data / "models" / "m1" / "weights.onnx", 1000)
    _write(data / "models" / "m1" / "weights2.onnx.part", 30)
    _write(data / "settings.json", 5)
    _write(data / "projects" / "p" / "scene.json", 5)
    _write(data / "jobs" / "j" / "output.svg", 5)
    _write(data / "datasets" / "d" / "a.png", 5)
    _write(data / "logs" / "sidecar.log", 5)
    return data


KEPT = (
    "models/m1/weights.onnx",
    "settings.json",
    "projects/p/scene.json",
    "jobs/j/output.svg",
    "datasets/d/a.png",
    "logs/sidecar.log",
)


def test_measure_counts_only_allowlist(root: Path) -> None:
    report = measure(root)
    assert (report.files, report.bytes) == (4, 380)


def test_clean_removes_own_temp_and_keeps_user_data(root: Path) -> None:
    report = clean(root)
    assert (report.files, report.bytes, report.skipped) == (4, 380, 0)
    assert list((root / "temp").iterdir()) == []
    assert list((root / "updates").iterdir()) == []
    assert not (root / "models" / "m1" / "weights2.onnx.part").exists()
    for name in KEPT:
        assert (root / name).exists(), name
    assert measure(root).bytes == 0


def test_purge_stale_keeps_recent_entries(root: Path) -> None:
    old = root / "temp" / "vectorforge-abc"
    _age(old / "input.bin", STALE_SECONDS + 60)
    _age(old, STALE_SECONDS + 60)
    report = purge_stale(root)
    assert report.files == 1
    assert not old.exists()
    assert (root / "temp" / "vectorforge-curved-1.png").exists()
    assert (root / "updates" / "VectorForge-setup.exe").exists()


def _link_dir(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False, capture_output=True
        )
        if result.returncode != 0:
            pytest.skip("cannot create a link or junction here")


def test_links_are_never_followed(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    precious = _write(outside / "precious.txt", 7)
    _link_dir(root / "temp" / "vectorforge-link", outside)
    nested = root / "temp" / "vectorforge-abc" / "inner"
    _link_dir(nested, outside)
    clean(root)
    assert precious.exists()
    assert measure(root).files == 0


@pytest.mark.skipif(sys.platform != "win32", reason="open files block deletion only on Windows")
def test_locked_file_is_skipped_without_crash(root: Path) -> None:
    locked = root / "temp" / "vectorforge-abc" / "input.bin"
    with open(locked, "rb"):
        report = clean(root)
    assert report.skipped == 1
    assert report.files == 3
    assert locked.exists()


def test_unreadable_entry_does_not_crash(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.unlink

    def refuse(self: Path, *args, **kwargs):
        if self.name == "input.bin":
            raise PermissionError("in use")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)
    report = clean(root)
    assert report.skipped == 1
    assert (root / "temp" / "vectorforge-abc" / "input.bin").exists()


def test_missing_folders_are_fine(tmp_path: Path) -> None:
    assert measure(tmp_path / "nothing").files == 0
    assert clean(tmp_path / "nothing").files == 0


def test_api_measures_cleans_and_refuses_while_busy(tmp_path: Path, monkeypatch) -> None:
    data = tmp_path / "api"
    monkeypatch.setenv("VECTORFORGE_TEMP_DIR", str(data / "temp"))
    config = SidecarConfig(
        session_token="test-session-token-0123456789",
        data_dir=str(data),
        models_dir=str(data / "models"),
        jobs_dir=str(data / "jobs"),
    )
    app = create_app(config)
    client = TestClient(
        app,
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer test-session-token-0123456789"},
    )
    scratch = _write(data / "temp" / "vectorforge-x" / "a.bin", 64)
    _age(scratch, 3600)
    _age(scratch.parent, 3600)
    body = client.get("/api/v1/temp").json()
    assert body["bytes"] == 64 and body["busy"] is False
    assert client.post("/api/v1/temp/clean").json()["bytes"] == 64
    assert not scratch.exists()

    from app.jobs.manager import JobManager

    monkeypatch.setattr(JobManager, "busy", lambda self: True)
    response = client.post("/api/v1/temp/clean")
    assert response.status_code == 409
    assert response.json()["code"] == "task_running"
