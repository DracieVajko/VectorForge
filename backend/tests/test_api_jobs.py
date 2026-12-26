"""HTTP contract for persistent jobs."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, ClassVar

from fastapi.testclient import TestClient

from app.config import SidecarConfig
from app.core.engine import EngineContext, EngineResult
from app.core.registry import EngineMetadata, EngineRegistry
from app.main import create_app

TOKEN = "test-session-token-1234567890"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class ApiJobEngine:
    id = "test.api_job"
    version = "0.1.0"
    capabilities: ClassVar[set[str]] = {"test"}

    def get_schema(self) -> dict[str, Any]:
        return {}

    async def initialize(self, config: dict[str, Any]) -> None:
        return None

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        if params.get("block"):
            while True:
                if context.cancellation.is_cancelled:
                    context.cancellation.check()
                await asyncio.sleep(0.01)
        return EngineResult(success=True, output={"node": context.node_id})

    async def shutdown(self) -> None:
        return None


def test_registry() -> EngineRegistry:
    registry = EngineRegistry()
    registry.register(ApiJobEngine(), EngineMetadata(id=ApiJobEngine.id, category="test"))
    return registry


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            engine_registry=test_registry(),
            config=SidecarConfig(
                session_token=TOKEN,
                jobs_dir=str(tmp_path / "jobs"),
                projects_dir=str(tmp_path / "projects"),
                models_dir=str(tmp_path / "models"),
            )
        ),
        base_url="http://127.0.0.1",
    )


def wait_for(client: TestClient, job_id: str, status: str, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/jobs/{job_id}", headers=AUTH)
        assert response.status_code == 200
        job = response.json()
        if job["status"] == status:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job never reached {status}")


def workflow(*, approval: bool = False, block: bool = False) -> dict[str, Any]:
    params = {"block": True} if block else {}
    return {
        "id": "api-job",
        "nodes": [
            {"id": "a", "engine": ApiJobEngine.id, "params": params},
            {
                "id": "b",
                "engine": ApiJobEngine.id,
                "inputs": ["a"],
                "approval_required": approval,
            },
        ],
    }


class TestJobApi:
    def test_create_get_events_and_delete(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            response = client.post(
                "/api/v1/jobs", json={"workflow": workflow(), "project_id": "p"}, headers=AUTH
            )
            assert response.status_code == 202
            created = response.json()
            assert created["status"] in ("queued", "running")

            job = wait_for(client, created["id"], "completed")
            assert job["workflow_id"] == "api-job"
            assert job["nodes"]["a"]["status"] == "completed"
            assert job["progress"] == {"completed": 2, "failed": 0, "skipped": 0, "total": 2}

            events = client.get(f"/api/v1/jobs/{job['id']}/events", headers=AUTH)
            assert events.status_code == 200
            payload = events.json()
            types = [event["type"] for event in payload["events"]]
            assert "job_created" in types
            assert "job_finished" in types
            assert payload["next_after"] == len(payload["events"])

            listing = client.get("/api/v1/jobs", headers=AUTH)
            assert listing.status_code == 200
            assert [item["id"] for item in listing.json()["jobs"]] == [job["id"]]

            assert client.delete(f"/api/v1/jobs/{job['id']}", headers=AUTH).status_code == 204
            assert client.get(f"/api/v1/jobs/{job['id']}", headers=AUTH).status_code == 404

    def test_approval_round_trip(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            created = client.post(
                "/api/v1/jobs", json={"workflow": workflow(approval=True)}, headers=AUTH
            ).json()
            job = wait_for(client, created["id"], "paused")
            assert job["pending_approval"] == "b"
            assert job["nodes"]["b"]["status"] == "awaiting_approval"

            approved = client.post(
                f"/api/v1/jobs/{job['id']}/approve", json={"approve": True}, headers=AUTH
            )
            assert approved.status_code == 200
            assert wait_for(client, job["id"], "completed")["nodes"]["b"]["status"] == "completed"

    def test_reject_round_trip(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            created = client.post(
                "/api/v1/jobs", json={"workflow": workflow(approval=True)}, headers=AUTH
            ).json()
            job = wait_for(client, created["id"], "paused")

            rejected = client.post(
                f"/api/v1/jobs/{job['id']}/approve", json={"approve": False}, headers=AUTH
            )
            assert rejected.status_code == 200
            assert wait_for(client, job["id"], "rejected")["nodes"]["b"]["status"] == "rejected"

    def test_cancel_running_job(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            created = client.post(
                "/api/v1/jobs", json={"workflow": workflow(block=True)}, headers=AUTH
            ).json()
            wait_for(client, created["id"], "running")
            response = client.post(f"/api/v1/jobs/{created['id']}/cancel", headers=AUTH)
            assert response.status_code == 200
            job = wait_for(client, created["id"], "cancelled")
            assert job["nodes"]["a"]["status"] == "cancelled"

    def test_unknown_engine_is_a_422(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            response = client.post(
                "/api/v1/jobs",
                json={"workflow": {"id": "bad", "nodes": [{"id": "a", "engine": "nope"}]}},
                headers=AUTH,
            )
            assert response.status_code == 422
            assert "engine not registered" in response.json()["detail"]

    def test_missing_job_is_a_404_and_auth_is_required(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            assert client.get("/api/v1/jobs/job-missing").status_code == 401
            assert client.get("/api/v1/jobs/job-missing", headers=AUTH).status_code == 404
            assert client.post("/api/v1/jobs/job-missing/cancel", headers=AUTH).status_code == 404

    def test_event_stream_closes_for_a_finished_job(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            created = client.post(
                "/api/v1/jobs", json={"workflow": workflow()}, headers=AUTH
            ).json()
            wait_for(client, created["id"], "completed")
            response = client.get(
                f"/api/v1/jobs/{created['id']}/events/stream", headers=AUTH
            )
            assert response.status_code == 200
            assert "text/event-stream" in response.headers["content-type"]
            assert "data:" in response.text
            assert "job_finished" in response.text
