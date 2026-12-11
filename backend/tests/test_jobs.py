"""Persistent job manager tests: checkpoints, approval, cancel, events."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, ClassVar

import pytest

from app.core.engine import EngineContext, EngineResult
from app.jobs.manager import (
    JobConflictError,
    JobManager,
    JobNotFoundError,
    JobStatus,
    JobValidationError,
)


class JobEngine:
    id = "fake.job"
    version = "0.1.0"
    capabilities: ClassVar[set[str]] = {"test"}

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.failures: dict[str, int] = {}
        self.blocked: set[str] = set()

    def get_schema(self) -> dict[str, Any]:
        return {}

    async def initialize(self, config: dict[str, Any]) -> None:
        return None

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        self.calls.append(context.node_id)
        if context.node_id in self.blocked:
            while True:
                if context.cancellation.is_cancelled:
                    context.cancellation.check()
                await asyncio.sleep(0.01)
        remaining = self.failures.get(context.node_id, 0)
        if remaining:
            self.failures[context.node_id] = remaining - 1
            return EngineResult(success=False, warnings=["transient"])
        return EngineResult(
            success=True,
            output={
                "node": context.node_id,
                "inputs": {name: result.output for name, result in context.inputs.items()},
            },
        )

    async def shutdown(self) -> None:
        return None


def definition(*, approval: bool = False) -> dict[str, Any]:
    return {
        "id": "job-test",
        "mode": "assisted",
        "nodes": [
            {"id": "a", "engine": "fake.job"},
            {
                "id": "b",
                "engine": "fake.job",
                "inputs": ["a"],
                "approval_required": approval,
            },
        ],
    }


def wait_for(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not met before the timeout")


def make_manager(tmp_path: Path, engine: JobEngine) -> JobManager:
    return JobManager(tmp_path / "jobs", {engine.id: engine}, max_workers=1)


class TestJobs:
    def test_job_runs_persists_checkpoints_and_events(self, tmp_path) -> None:
        engine = JobEngine()
        manager = make_manager(tmp_path, engine)
        try:
            job = manager.create(definition(), project_id="p1")
            wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)

            record = manager.get(job.id)
            assert engine.calls == ["a", "b"]
            assert record.nodes["a"]["status"] == "completed"
            assert record.nodes["a"]["result"]["output"]["node"] == "a"
            assert record.nodes["b"]["result"]["output"]["inputs"]["a"]["node"] == "a"

            events = manager.events(job.id)
            types = [event["type"] for event in events]
            assert types[0] == "job_created"
            assert "node_completed" in types
            assert types[-1] == "job_finished"
            assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
            assert all("result" not in event for event in events)

            reloaded = make_manager(tmp_path, JobEngine())
            try:
                persisted = reloaded.get(job.id)
                assert persisted.status is JobStatus.COMPLETED
                assert persisted.nodes["a"]["result"]["output"]["node"] == "a"
            finally:
                reloaded.shutdown()
        finally:
            manager.shutdown()

    def test_approval_pauses_then_approve_resumes(self, tmp_path) -> None:
        engine = JobEngine()
        manager = make_manager(tmp_path, engine)
        try:
            job = manager.create(definition(approval=True))
            wait_for(
                lambda: manager.get(job.id).status is JobStatus.PAUSED
                and manager.get(job.id).pending_approval == "b"
            )
            assert engine.calls == ["a"]

            manager.approve(job.id, True)
            wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)
            assert engine.calls == ["a", "b"]
            assert manager.get(job.id).nodes["b"]["status"] == "completed"
        finally:
            manager.shutdown()

    def test_reject_marks_the_job_rejected(self, tmp_path) -> None:
        manager = make_manager(tmp_path, JobEngine())
        try:
            job = manager.create(definition(approval=True))
            wait_for(lambda: manager.get(job.id).status is JobStatus.PAUSED)

            manager.approve(job.id, False)
            wait_for(lambda: manager.get(job.id).status is JobStatus.REJECTED)
            record = manager.get(job.id)
            assert record.nodes["b"]["status"] == "rejected"
            assert "rejected" in (record.error or "")
        finally:
            manager.shutdown()

    def test_cancel_stops_a_running_job(self, tmp_path) -> None:
        engine = JobEngine()
        engine.blocked.add("a")
        manager = make_manager(tmp_path, engine)
        try:
            job = manager.create(definition())
            wait_for(lambda: manager.get(job.id).status is JobStatus.RUNNING)
            manager.cancel(job.id)
            wait_for(lambda: manager.get(job.id).status is JobStatus.CANCELLED)
            assert manager.get(job.id).nodes["a"]["status"] == "cancelled"
        finally:
            engine.blocked.clear()
            manager.shutdown()

    def test_running_job_registers_its_token_before_status_is_visible(self, tmp_path) -> None:
        engine = JobEngine()
        engine.blocked.add("a")
        manager = make_manager(tmp_path, engine)
        try:
            job = manager.create(definition())
            wait_for(lambda: manager.get(job.id).status is JobStatus.RUNNING)

            token = manager._tokens.get(job.id)
            assert token is not None, "RUNNING must never be visible without a token"
            manager.cancel(job.id)
            assert token.is_cancelled is True
            wait_for(lambda: manager.get(job.id).status is JobStatus.CANCELLED)
        finally:
            engine.blocked.clear()
            manager.shutdown()

    def test_cancel_while_queued_prevents_execution(self, tmp_path) -> None:
        engine = JobEngine()
        engine.blocked.add("a")
        manager = make_manager(tmp_path, engine)
        try:
            first = manager.create(definition())
            wait_for(lambda: manager.get(first.id).status is JobStatus.RUNNING)
            wait_for(lambda: "a" in engine.calls)
            second = manager.create(definition())
            assert manager.get(second.id).status is JobStatus.QUEUED

            manager.cancel(second.id)
            wait_for(lambda: manager.get(second.id).status is JobStatus.CANCELLED)
            assert manager.get(second.id).nodes["a"]["status"] == "cancelled"

            engine.blocked.clear()
            manager.cancel(first.id)
            wait_for(lambda: manager.get(first.id).status is JobStatus.CANCELLED)
            assert engine.calls.count("a") == 1
        finally:
            engine.blocked.clear()
            manager.shutdown()

    def test_resume_reruns_only_the_failed_node(self, tmp_path) -> None:
        engine = JobEngine()
        engine.failures["b"] = 1
        manager = make_manager(tmp_path, engine)
        try:
            job = manager.create(definition())
            wait_for(lambda: manager.get(job.id).status is JobStatus.FAILED)
            assert engine.calls == ["a", "b"]

            manager.resume(job.id)
            wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)
            assert engine.calls == ["a", "b", "b"]
        finally:
            manager.shutdown()

    def test_interrupted_job_resumes_from_the_last_checkpoint(self, tmp_path) -> None:
        engine = JobEngine()
        engine.blocked.add("b")
        manager = make_manager(tmp_path, engine)
        job = manager.create(definition())
        wait_for(
            lambda: manager.get(job.id).nodes["a"]["status"] == "completed"
            and manager.get(job.id).nodes["b"]["status"] == "running"
        )
        engine.blocked.clear()
        manager.shutdown()

        # Simulate a sidecar crash: the file still says running.
        job_file = tmp_path / "jobs" / job.id / "job.json"
        data = json.loads(job_file.read_text(encoding="utf-8"))
        data["status"] = "running"
        job_file.write_text(json.dumps(data), encoding="utf-8")

        resumed_engine = JobEngine()
        resumed = make_manager(tmp_path, resumed_engine)
        try:
            assert resumed.get(job.id).status is JobStatus.INTERRUPTED
            resumed.resume(job.id)
            wait_for(lambda: resumed.get(job.id).status is JobStatus.COMPLETED)
            assert resumed_engine.calls == ["b"]
            assert resumed.get(job.id).nodes["a"]["result"]["output"]["node"] == "a"
        finally:
            resumed.shutdown()

    def test_validation_and_path_safety(self, tmp_path) -> None:
        manager = make_manager(tmp_path, JobEngine())
        try:
            with pytest.raises(JobValidationError, match="engine not registered"):
                manager.create(
                    {"id": "bad", "nodes": [{"id": "a", "engine": "missing.engine"}]}
                )
            with pytest.raises(JobValidationError):
                manager.create({"id": "empty", "nodes": []})
            with pytest.raises(JobValidationError):
                manager.create(definition(), project_id="")
            with pytest.raises(JobNotFoundError):
                manager.get("../escape")
            with pytest.raises(JobNotFoundError):
                manager.events("../escape")
        finally:
            manager.shutdown()

    def test_conflicting_actions_are_rejected(self, tmp_path) -> None:
        manager = make_manager(tmp_path, JobEngine())
        try:
            job = manager.create(definition())
            wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)
            with pytest.raises(JobConflictError):
                manager.approve(job.id, True)
            with pytest.raises(JobConflictError):
                manager.resume(job.id)
        finally:
            manager.shutdown()

    def test_finished_job_can_be_deleted(self, tmp_path) -> None:
        manager = make_manager(tmp_path, JobEngine())
        try:
            job = manager.create(definition())
            wait_for(lambda: manager.get(job.id).status is JobStatus.COMPLETED)
            manager.delete(job.id)
            assert not (tmp_path / "jobs" / job.id).exists()
            with pytest.raises(JobNotFoundError):
                manager.get(job.id)
        finally:
            manager.shutdown()
