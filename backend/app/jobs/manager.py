"""Persistent workflow jobs.

Each job is a directory under the app data ``jobs`` folder:

    jobs/<job-id>/job.json      definition, statuses, checkpoint results
    jobs/<job-id>/events.jsonl  append-only progress log

A job runs in its own thread (so CPU-heavy engines do not block the API event
loop), observes a shared cancellation token, and persists after every node so
an interrupted process can resume from the last completed node. Approval gates
pause the job; ``approve`` resumes it with the user's decision.
"""

from __future__ import annotations

import asyncio
import copy
import functools
import json
import logging
import re
import shutil
import threading
import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from app.core.cancellation import CancellationToken
from app.core.engine import Engine, EngineResult
from app.core.files import retry_locked
from app.core.workflow import (
    NodeStatus,
    RunStatus,
    WorkflowEngine,
    WorkflowRun,
    WorkflowValidationError,
    parse_workflow,
)

logger = logging.getLogger(__name__)

# Module-level alias: inside JobManager, ``list`` is a method and would
# shadow the builtin in annotations.
EventList = list[dict[str, Any]]

JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
EVENT_FILE = "events.jsonl"
JOB_FILE = "job.json"


class JobError(Exception):
    """Base job error."""


class JobNotFoundError(JobError):
    """No job with that id."""


class JobConflictError(JobError):
    """The job is not in a state that allows the requested action."""


class JobValidationError(JobError):
    """The definition or project id is invalid."""


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    INTERRUPTED = "interrupted"


TERMINAL = frozenset(
    {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.REJECTED}
)
RESUMABLE = frozenset({JobStatus.INTERRUPTED, JobStatus.FAILED})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _result_to_dict(result: EngineResult) -> dict[str, Any]:
    return {
        "success": result.success,
        "output": result.output,
        "metrics": result.metrics,
        "warnings": list(result.warnings),
    }


def _result_from_dict(data: Mapping[str, Any]) -> EngineResult:
    return EngineResult(
        success=bool(data.get("success", False)),
        output=dict(data.get("output") or {}),
        metrics=dict(data.get("metrics") or {}),
        warnings=list(data.get("warnings") or []),
    )


def _new_node_state() -> dict[str, Any]:
    return {"status": NodeStatus.PENDING.value, "attempts": 0, "error": None, "result": None}


def _require_job_id(data: Mapping[str, Any]) -> str:
    job_id = data.get("id")
    if not isinstance(job_id, str) or not JOB_ID.match(job_id):
        raise ValueError("invalid job id")
    return job_id


def _require_mapping_field(
    data: Mapping[str, Any], key: str, error_type: type[Exception], message: str
) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise error_type(message)
    return value


def _parse_job_status(data: Mapping[str, Any]) -> JobStatus:
    try:
        return JobStatus(str(data.get("status")))
    except ValueError as exc:
        raise ValueError(f"invalid job status: {data.get('status')!r}") from exc


def _parse_event_count(data: Mapping[str, Any]) -> int:
    event_count = data.get("event_count", 0)
    if not isinstance(event_count, int) or event_count < 0:
        raise ValueError("invalid event count")
    return event_count


class JobRecord:
    """Mutable job state with a JSON representation."""

    def __init__(
        self,
        *,
        id: str,
        project_id: str,
        definition: dict[str, Any],
        status: JobStatus,
        nodes: dict[str, dict[str, Any]],
        pending_approval: str | None = None,
        approval_decision: bool | None = None,
        error: str | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
        event_count: int = 0,
    ) -> None:
        self.id = id
        self.project_id = project_id
        self.definition = definition
        self.status = status
        self.nodes = nodes
        self.pending_approval = pending_approval
        self.approval_decision = approval_decision
        self.error = error
        self.created_at = created_at or _now()
        self.updated_at = updated_at or self.created_at
        self.event_count = event_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "definition": self.definition,
            "status": self.status.value,
            "nodes": self.nodes,
            "pending_approval": self.pending_approval,
            "approval_decision": self.approval_decision,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "event_count": self.event_count,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> JobRecord:
        job_id = _require_job_id(data)
        definition = _require_mapping_field(data, "definition", TypeError, "invalid definition")
        nodes = _require_mapping_field(data, "nodes", TypeError, "invalid node states")
        status = _parse_job_status(data)
        event_count = _parse_event_count(data)
        return cls(
            id=job_id,
            project_id=str(data.get("project_id") or "project"),
            definition=definition,
            status=status,
            nodes={str(key): dict(value) for key, value in nodes.items()},
            pending_approval=(
                str(data["pending_approval"]) if data.get("pending_approval") else None
            ),
            approval_decision=(
                bool(data["approval_decision"])
                if data.get("approval_decision") is not None
                else None
            ),
            error=str(data["error"]) if data.get("error") else None,
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
            event_count=event_count,
        )


class WorkerSlots:
    """A semaphore whose size can change while jobs are waiting."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._busy = 0
        self._changed = threading.Condition()

    def resize(self, size: int) -> None:
        with self._changed:
            self._size = max(1, size)
            self._changed.notify_all()

    def __enter__(self) -> None:
        with self._changed:
            self._changed.wait_for(lambda: self._busy < self._size)
            self._busy += 1

    def __exit__(self, *_exc: object) -> None:
        with self._changed:
            self._busy -= 1
            self._changed.notify_all()


class JobManager:
    """Create, run, persist and resume workflow jobs."""

    def __init__(
        self,
        jobs_dir: str | Path,
        engines: Mapping[str, Engine],
        *,
        max_workers: int = 1,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._workflow = WorkflowEngine(dict(engines))
        self._records: dict[str, JobRecord] = {}
        self._tokens: dict[str, CancellationToken] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._restart: set[str] = set()
        self._lock = threading.RLock()
        self._slots = WorkerSlots(max_workers)
        self.load_warnings: list[str] = []
        self._load()

    # -- storage ---------------------------------------------------------

    def _dir(self, job_id: str) -> Path:
        if not JOB_ID.match(job_id):
            raise JobNotFoundError(f"invalid job id: {job_id!r}")
        return self.jobs_dir / job_id

    def _load(self) -> None:
        for entry in sorted(self.jobs_dir.iterdir()):
            if not entry.is_dir():
                continue
            try:
                job_file = entry / JOB_FILE
                data = json.loads(
                    retry_locked(functools.partial(job_file.read_text, encoding="utf-8"))
                )
                record = JobRecord.from_dict(data)
            except (OSError, ValueError, TypeError) as exc:
                self.load_warnings.append(f"job {entry.name} skipped: {exc}")
                continue
            if record.status in (
                JobStatus.QUEUED,
                JobStatus.RUNNING,
                JobStatus.CANCELLING,
            ):
                # The sidecar died while this job was active. Keep the
                # completed node checkpoints and let the user resume.
                record.status = JobStatus.INTERRUPTED
                record.updated_at = _now()
                self._persist(record)
            self._records[record.id] = record

    def _persist(self, record: JobRecord) -> None:
        directory = self._dir(record.id)
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f".{JOB_FILE}.tmp"
        text = json.dumps(record.to_dict(), indent=2, default=str)
        temporary.write_text(text, encoding="utf-8")
        retry_locked(lambda: temporary.replace(directory / JOB_FILE))

    def _append_event(self, record: JobRecord, event: Mapping[str, Any]) -> None:
        record.event_count += 1
        payload = {"seq": record.event_count, "ts": _now(), **event}
        line = json.dumps(payload, default=str)
        with open(self._dir(record.id) / EVENT_FILE, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()

    # -- public API ------------------------------------------------------

    def create(
        self,
        definition_data: Mapping[str, Any],
        project_id: str = "project",
        files: Mapping[str, bytes] | None = None,
    ) -> JobRecord:
        """Create and start a job; ``files`` are stored in its folder first."""
        if not isinstance(definition_data, Mapping):
            raise JobValidationError("workflow definition must be an object")
        if not isinstance(project_id, str) or not project_id or len(project_id) > 200:
            raise JobValidationError("project_id must be a non-empty string (max 200)")
        try:
            definition = parse_workflow(definition_data)
        except WorkflowValidationError as exc:
            raise JobValidationError(str(exc)) from exc

        missing = sorted(
            {node.engine for node in definition.nodes if not self._workflow.has_engine(node.engine)}
        )
        if missing:
            raise JobValidationError("engine not registered: " + ", ".join(missing))

        job_id = f"job-{uuid.uuid4().hex}"
        record = JobRecord(
            id=job_id,
            project_id=project_id,
            definition=dict(definition_data),
            status=JobStatus.QUEUED,
            nodes={node.id: _new_node_state() for node in definition.nodes},
        )
        with self._lock:
            self._persist(record)
            for name, data in (files or {}).items():
                (self._dir(job_id) / name).write_bytes(data)
            self._records[job_id] = record
            self._append_event(
                record,
                {
                    "type": "job_created",
                    "workflow_id": definition.id,
                    "nodes": len(definition.nodes),
                },
            )
            self._spawn(record)
            return copy.deepcopy(record)

    def set_max_workers(self, count: int) -> None:
        """How many jobs may run at the same time; waiting jobs start at once."""
        self._slots.resize(count)

    def _workflow_engine(self, engine_id: str) -> Engine | None:
        return self._workflow._engines.get(engine_id)

    def get(self, job_id: str) -> JobRecord:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job not found: {job_id!r}")
            return copy.deepcopy(record)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            records = sorted(
                self._records.values(), key=lambda record: record.created_at, reverse=True
            )
            return [self._summary(record) for record in records]

    def busy(self) -> bool:
        """True while any job is queued, running or being cancelled."""
        active = (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CANCELLING)
        with self._lock:
            return any(record.status in active for record in self._records.values())

    def summary(self, record: JobRecord) -> dict[str, Any]:
        return self._summary(record)

    def _summary(self, record: JobRecord) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for state in record.nodes.values():
            status = str(state.get("status", "pending"))
            counts[status] = counts.get(status, 0) + 1
        total = len(record.nodes)
        return {
            "id": record.id,
            "project_id": record.project_id,
            "workflow_id": str(record.definition.get("id", "")),
            "name": str(record.definition.get("name", "")),
            "status": record.status.value,
            "pending_approval": record.pending_approval,
            "error": record.error,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "event_count": record.event_count,
            "progress": {
                "completed": counts.get(NodeStatus.COMPLETED.value, 0),
                "failed": counts.get(NodeStatus.FAILED.value, 0),
                "skipped": counts.get(NodeStatus.SKIPPED.value, 0),
                "total": total,
            },
        }

    @staticmethod
    def _cancel_open_nodes(record: JobRecord) -> None:
        for state in record.nodes.values():
            if state.get("status") in (
                NodeStatus.PENDING.value,
                NodeStatus.RUNNING.value,
                NodeStatus.AWAITING_APPROVAL.value,
            ):
                state["status"] = NodeStatus.CANCELLED.value

    def cancel(self, job_id: str) -> JobRecord:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job not found: {job_id!r}")
            if record.status in TERMINAL:
                return copy.deepcopy(record)
            token = self._tokens.get(job_id)
            if token is not None:
                token.cancel()
            if record.status in (
                JobStatus.QUEUED,
                JobStatus.PAUSED,
                JobStatus.INTERRUPTED,
            ):
                record.status = JobStatus.CANCELLED
                record.pending_approval = None
                record.approval_decision = None
                self._cancel_open_nodes(record)
            else:
                record.status = JobStatus.CANCELLING
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, {"type": "cancel_requested"})
            return copy.deepcopy(record)

    def approve(self, job_id: str, approve: bool) -> JobRecord:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job not found: {job_id!r}")
            if record.status is not JobStatus.PAUSED or not record.pending_approval:
                raise JobConflictError("job is not waiting for approval")
            node_id = record.pending_approval
            record.approval_decision = bool(approve)
            state = record.nodes.setdefault(node_id, _new_node_state())
            state["status"] = NodeStatus.PENDING.value
            record.status = JobStatus.QUEUED
            record.error = None
            record.updated_at = _now()
            self._persist(record)
            self._append_event(
                record,
                {
                    "type": "approval_granted" if approve else "approval_denied",
                    "node_id": node_id,
                },
            )
            self._spawn(record)
            return copy.deepcopy(record)

    def resume(self, job_id: str) -> JobRecord:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job not found: {job_id!r}")
            if record.status is JobStatus.PAUSED and record.pending_approval:
                raise JobConflictError("job is waiting for approval; use approve")
            if record.status not in RESUMABLE:
                raise JobConflictError(
                    f"job status {record.status.value!r} cannot be resumed"
                )
            record.status = JobStatus.QUEUED
            record.error = None
            record.pending_approval = None
            record.approval_decision = None
            for state in record.nodes.values():
                if state.get("status") in (
                    NodeStatus.RUNNING.value,
                    NodeStatus.AWAITING_APPROVAL.value,
                ):
                    state["status"] = NodeStatus.PENDING.value
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, {"type": "job_resumed"})
            self._spawn(record)
            return copy.deepcopy(record)

    def delete(self, job_id: str) -> None:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job not found: {job_id!r}")
            if record.status not in TERMINAL:
                raise JobConflictError("only finished jobs can be deleted")
            directory = self._dir(job_id)
            self._records.pop(job_id, None)
            self._threads.pop(job_id, None)
        shutil.rmtree(directory, ignore_errors=True)

    def events(self, job_id: str, after: int = 0, limit: int = 500) -> EventList:
        path = self._dir(job_id) / EVENT_FILE
        if not path.exists():
            return []
        events: list[dict[str, Any]] = []
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    logger.warning("skipping malformed job event line in %s: %s", path, exc)
                    continue
                if int(event.get("seq", 0)) <= after:
                    continue
                events.append(event)
                if len(events) >= limit:
                    break
        return events

    async def stream_events(self, job_id: str, after: int = 0) -> AsyncIterator[str]:
        """Server-sent events; ends when a terminal job has no new events."""
        self.get(job_id)  # validates existence
        last = after
        while True:
            events = self.events(job_id, after=last)
            for event in events:
                last = int(event["seq"])
                yield f"data: {json.dumps(event)}\n\n"
            record = self.get(job_id)
            if record.status in TERMINAL and not events:
                break
            await asyncio.sleep(0.5)

    def shutdown(self) -> None:
        with self._lock:
            tokens = list(self._tokens.values())
            threads = list(self._threads.values())
        for token in tokens:
            token.cancel()
        for thread in threads:
            thread.join(timeout=5)

    # -- execution -------------------------------------------------------

    def _spawn(self, record: JobRecord) -> None:
        current = self._threads.get(record.id)
        if current is not None and current.is_alive():
            # The previous run is still unwinding (for example the approval
            # pause that has just been resolved). Ask it to start the next
            # generation when it leaves the semaphore.
            self._restart.add(record.id)
            return
        self._start_thread(record)

    def _start_thread(self, record: JobRecord) -> None:
        thread = threading.Thread(
            target=self._run_job,
            args=(record.id,),
            name=f"vectorforge-{record.id}",
            daemon=True,
        )
        self._threads[record.id] = thread
        thread.start()

    def _begin_job_run(self, job_id: str) -> CancellationToken | None:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                return None
            if record.status in (JobStatus.CANCELLED, JobStatus.CANCELLING):
                return None
            if record.status is JobStatus.COMPLETED:
                return None
            # Register the token before RUNNING becomes visible. Otherwise
            # cancel() can run in the gap, find no token and let the worker
            # start a new one.
            token = CancellationToken()
            self._tokens[job_id] = token
            record.status = JobStatus.RUNNING
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, {"type": "job_running"})
            return token

    def _finishing_cancellation(self, job_id: str) -> bool:
        """Complete a cancel that arrived before the worker started executing."""
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                return True
            if record.status is not JobStatus.CANCELLING:
                return False
            record.status = JobStatus.CANCELLED
            self._cancel_open_nodes(record)
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, {"type": "job_cancelled"})
            return True

    def _record_job_crash(self, job_id: str, error: BaseException) -> None:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                return
            record.status = JobStatus.FAILED
            record.error = str(error)
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, {"type": "job_crashed", "error": str(error)})

    def _restart_if_queued(self, job_id: str) -> None:
        with self._lock:
            restart = job_id in self._restart
            self._restart.discard(job_id)
            record = self._records.get(job_id)
            if restart and record is not None and record.status is JobStatus.QUEUED:
                self._start_thread(record)

    def _run_job(self, job_id: str) -> None:
        with self._slots:
            token = self._begin_job_run(job_id)
            if token is None:
                return
            try:
                if self._finishing_cancellation(job_id):
                    return
                asyncio.run(self._execute(job_id, token))
            except Exception as exc:
                logger.exception("job %s crashed", job_id)
                self._record_job_crash(job_id, exc)
            finally:
                self._tokens.pop(job_id, None)
        self._restart_if_queued(job_id)

    def _approve_pending(self, job_id: str, node_id: str) -> bool | None:
        with self._lock:
            record = self._records[job_id]
            if record.pending_approval != node_id:
                return None
            decision = record.approval_decision
            record.pending_approval = None
            record.approval_decision = None
            self._persist(record)
            return decision

    @staticmethod
    def _apply_run_outcome(record: JobRecord, run: WorkflowRun, *, rejected: bool) -> None:
        if run.status is RunStatus.COMPLETED:
            record.status = JobStatus.COMPLETED
            record.error = None
        elif run.status is RunStatus.CANCELLED:
            record.status = JobStatus.CANCELLED
            record.error = None
            JobManager._cancel_open_nodes(record)
        elif run.status is RunStatus.PAUSED and rejected:
            record.status = JobStatus.REJECTED
            record.error = run.error
        elif run.status is RunStatus.PAUSED:
            record.status = JobStatus.PAUSED
            record.error = None
        else:
            record.status = JobStatus.FAILED
            record.error = run.error

    def _record_run_outcome(self, job_id: str, run: WorkflowRun) -> None:
        with self._lock:
            current = self._records.get(job_id)
            if current is None:
                return
            if current.status is JobStatus.QUEUED:
                # The user approved or resumed while the paused run was still
                # unwinding. The next generation owns the final state.
                return
            if current.status is JobStatus.CANCELLING:
                # Cancel arrived while the run was finishing; the user's
                # request wins over a late COMPLETED result.
                current.status = JobStatus.CANCELLED
                current.error = None
                for state in current.nodes.values():
                    if state.get("status") == NodeStatus.RUNNING.value:
                        state["status"] = NodeStatus.CANCELLED.value
                current.updated_at = _now()
                self._persist(current)
                self._append_event(current, {"type": "job_cancelled"})
                return
            awaiting = [
                node_id
                for node_id, node_run in run.node_runs.items()
                if node_run.status is NodeStatus.AWAITING_APPROVAL
            ]
            rejected = any(
                node_run.status is NodeStatus.REJECTED
                for node_run in run.node_runs.values()
            )
            current.pending_approval = awaiting[0] if awaiting else None
            self._apply_run_outcome(current, run, rejected=rejected)
            current.updated_at = _now()
            self._persist(current)
            # job_finished was already published atomically in _handle_event
            # when run_finished COMPLETED was received; do not duplicate here.

    async def _execute(self, job_id: str, token: CancellationToken) -> None:
        with self._lock:
            record = self._records[job_id]
            definition = parse_workflow(record.definition)
            completed = {
                node_id: _result_from_dict(state["result"])
                for node_id, state in record.nodes.items()
                if state.get("status") == NodeStatus.COMPLETED.value
                and isinstance(state.get("result"), dict)
            }
            project_id = record.project_id
        run = await self._workflow.execute(
            definition,
            project_id=project_id,
            job_id=job_id,
            resume=completed,
            approve=lambda node_id: self._approve_pending(job_id, node_id),
            cancel=token,
            on_event=lambda event: self._handle_event(job_id, event),
        )
        self._record_run_outcome(job_id, run)

    def _apply_node_event(
        self,
        record: JobRecord,
        state: dict[str, Any],
        node_id: str,
        event_type: str,
        payload: Mapping[str, Any],
        result: Any,
    ) -> None:
        if event_type == "node_started":
            state["status"] = NodeStatus.RUNNING.value
            state["attempts"] = int(payload.get("attempt", state["attempts"]))
            state["error"] = None
        elif event_type == "node_completed":
            state["status"] = NodeStatus.COMPLETED.value
            state["attempts"] = int(payload.get("attempt", state["attempts"]))
            state["error"] = None
            if isinstance(result, EngineResult):
                state["result"] = _result_to_dict(result)
        elif event_type == "node_attempt_failed":
            state["error"] = str(payload.get("error", ""))
        elif event_type == "node_failed":
            state["status"] = NodeStatus.FAILED.value
            state["error"] = str(payload.get("error", ""))
        elif event_type == "node_skipped":
            state["status"] = NodeStatus.SKIPPED.value
        elif event_type == "approval_required":
            state["status"] = NodeStatus.AWAITING_APPROVAL.value
            record.pending_approval = node_id
            record.status = JobStatus.PAUSED
        elif event_type == "approval_rejected":
            state["status"] = NodeStatus.REJECTED.value
            state["error"] = str(payload.get("error", ""))
            record.status = JobStatus.REJECTED
            record.error = state["error"]

    def _apply_run_event(
        self, record: JobRecord, event_type: str, payload: Mapping[str, Any]
    ) -> None:
        if event_type == "run_started":
            if record.status is not JobStatus.CANCELLING:
                record.status = JobStatus.RUNNING
            return
        if event_type != "run_finished":
            return
        status = str(payload.get("status", ""))
        if status == RunStatus.COMPLETED.value:
            if record.status is not JobStatus.CANCELLING:
                record.status = JobStatus.COMPLETED
        elif status == RunStatus.CANCELLED.value:
            record.status = JobStatus.CANCELLED
            self._cancel_open_nodes(record)
        elif status == RunStatus.FAILED.value:
            record.status = JobStatus.FAILED
            record.error = str(payload.get("error") or "")
        elif status == RunStatus.PAUSED.value and record.status not in (
            JobStatus.REJECTED,
            JobStatus.QUEUED,
            JobStatus.CANCELLED,
            JobStatus.CANCELLING,
        ):
            record.status = JobStatus.PAUSED

    def _handle_event(self, job_id: str, event: Mapping[str, Any]) -> None:
        payload = dict(event)
        result = payload.pop("result", None)
        event_type = str(payload.get("type", ""))
        node_id = payload.get("node_id")
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                return
            if isinstance(node_id, str):
                state = record.nodes.setdefault(node_id, _new_node_state())
                self._apply_node_event(record, state, node_id, event_type, payload, result)
            self._apply_run_event(record, event_type, payload)
            record.updated_at = _now()
            self._persist(record)
            self._append_event(record, payload)
            # Publish job_finished atomically with run_finished COMPLETED so
            # readers never observe COMPLETED without job_finished (race
            # condition between event handler and _record_run_outcome).
            if (
                event_type == "run_finished"
                and str(payload.get("status", "")) == RunStatus.COMPLETED.value
            ):
                self._append_event(
                    record,
                    {
                        "type": "job_finished",
                        "status": record.status.value,
                        "error": record.error,
                    },
                )
