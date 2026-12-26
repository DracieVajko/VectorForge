"""Persistent workflow job routes: create, inspect, approve, cancel, events."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.api.schemas import (
    JobApproveRequest,
    JobCreateRequest,
    JobEventsResponse,
    JobListResponse,
    JobOut,
    JobSummaryOut,
)
from app.jobs.manager import (
    JobConflictError,
    JobManager,
    JobNotFoundError,
    JobRecord,
    JobValidationError,
)


def job_out(manager: JobManager, record: JobRecord) -> JobOut:
    data = record.to_dict()
    data.pop("approval_decision", None)
    data["workflow_id"] = str(record.definition.get("id", ""))
    data["name"] = str(record.definition.get("name", ""))
    data["progress"] = manager.summary(record)["progress"]
    return JobOut(**data)


def register_job_routes(app: FastAPI, manager: JobManager) -> None:
    @app.post("/api/v1/jobs", response_model=JobOut, status_code=202)
    def create_job(request: JobCreateRequest) -> JobOut:
        try:
            record = manager.create(request.workflow, request.project_id)
        except JobValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return job_out(manager, record)

    @app.get("/api/v1/jobs", response_model=JobListResponse)
    def list_jobs() -> JobListResponse:
        return JobListResponse(
            jobs=[JobSummaryOut(**job) for job in manager.list()],
            warnings=manager.load_warnings,
        )

    @app.get("/api/v1/jobs/{job_id}", response_model=JobOut)
    def get_job(job_id: str) -> JobOut:
        try:
            return job_out(manager, manager.get(job_id))
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/v1/jobs/{job_id}/cancel", response_model=JobOut)
    def cancel_job(job_id: str) -> JobOut:
        try:
            return job_out(manager, manager.cancel(job_id))
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/v1/jobs/{job_id}/approve", response_model=JobOut)
    def approve_job(job_id: str, request: JobApproveRequest) -> JobOut:
        try:
            return job_out(manager, manager.approve(job_id, request.approve))
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/v1/jobs/{job_id}/resume", response_model=JobOut)
    def resume_job(job_id: str) -> JobOut:
        try:
            return job_out(manager, manager.resume(job_id))
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.delete("/api/v1/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str) -> None:
        try:
            manager.delete(job_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/v1/jobs/{job_id}/events", response_model=JobEventsResponse)
    def job_events(
        job_id: str,
        after: int = Query(0, ge=0),
        limit: int = Query(500, ge=1, le=5000),
    ) -> JobEventsResponse:
        try:
            events = manager.events(job_id, after=after, limit=limit)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        next_after = int(events[-1]["seq"]) if events else after
        return JobEventsResponse(events=events, next_after=next_after)

    @app.get("/api/v1/jobs/{job_id}/events/stream")
    async def job_event_stream(job_id: str, after: int = Query(0, ge=0)) -> Any:
        try:
            manager.get(job_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return StreamingResponse(
            manager.stream_events(job_id, after=after),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
