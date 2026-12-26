"""A file that Windows locks for a moment must not lose a job."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_jobs import JobEngine, definition, make_manager, wait_for

from app.jobs.manager import JOB_FILE, JobStatus


def _refuse(monkeypatch: pytest.MonkeyPatch, method: str, times: int) -> list[int]:
    """Make ``Path.<method>`` fail for the job file the first ``times`` calls."""
    left = [times]
    original = getattr(Path, method)

    def locked(self: Path, *args: object, **kwargs: object) -> object:
        if JOB_FILE in self.name and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "Permission denied")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, locked)
    return left


def _finished_job(tmp_path: Path) -> str:
    manager = make_manager(tmp_path, JobEngine())
    try:
        job = manager.create(definition(), project_id="p1")
        wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)
        return job.id
    finally:
        manager.shutdown()


def test_a_job_file_locked_for_a_moment_is_still_loaded(tmp_path, monkeypatch) -> None:
    job_id = _finished_job(tmp_path)
    left = _refuse(monkeypatch, "read_text", 3)
    manager = make_manager(tmp_path, JobEngine())
    try:
        assert left == [0]
        assert manager.get(job_id).status is JobStatus.COMPLETED
        assert manager.load_warnings == []
    finally:
        manager.shutdown()


def test_a_job_is_saved_when_its_file_is_locked_for_a_moment(tmp_path, monkeypatch) -> None:
    left = _refuse(monkeypatch, "replace", 3)
    _finished_job(tmp_path)
    assert left == [0]


def test_a_lasting_refusal_is_reported(tmp_path, monkeypatch) -> None:
    job_id = _finished_job(tmp_path)
    _refuse(monkeypatch, "read_text", 1000)
    manager = make_manager(tmp_path, JobEngine())
    try:
        assert [job["id"] for job in manager.list()] == []
        assert job_id in manager.load_warnings[0]
    finally:
        manager.shutdown()
