"""DAG workflow engine.

Executes a validated workflow definition (docs/13, docs/15) over registered
engines. Supports skip, retry, approval gates and cancellation. Nodes are
executed in a deterministic topological order; each node receives the
outputs of its upstream dependencies in ``params["inputs"]``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.core.engine import Engine, EngineContext, EngineResult


class WorkflowError(Exception):
    """Base workflow error."""


class WorkflowValidationError(WorkflowError):
    """The workflow definition is malformed or cyclic."""


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"
    AWAITING_APPROVAL = "awaiting_approval"
    REJECTED = "rejected"


class RunStatus(str, Enum):
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class WorkflowNode:
    id: str
    engine: str
    inputs: tuple[str, ...] = ()
    params: Mapping[str, Any] = field(default_factory=dict)
    approval_required: bool = False
    max_attempts: int = 1


@dataclass(frozen=True)
class WorkflowDefinition:
    id: str
    mode: str
    nodes: tuple[WorkflowNode, ...]

    def by_id(self) -> dict[str, WorkflowNode]:
        return {node.id: node for node in self.nodes}

    def topological_order(self) -> list[str]:
        """Deterministic topological order (declaration order breaks ties)."""
        known = [node.id for node in self.nodes]
        index = {node_id: i for i, node_id in enumerate(known)}
        deps: dict[str, set[str]] = {
            node.id: {name for name in node.inputs if name in index} for node in self.nodes
        }
        dependents: dict[str, set[str]] = {node_id: set() for node_id in known}
        for node_id, node_deps in deps.items():
            for dep in node_deps:
                dependents[dep].add(node_id)

        ready = sorted((n for n in known if not deps[n]), key=index.get)
        order: list[str] = []
        while ready:
            node_id = ready.pop(0)
            order.append(node_id)
            for dependent in sorted(dependents[node_id], key=index.get):
                deps[dependent].discard(node_id)
                if not deps[dependent]:
                    ready.append(dependent)

        if len(order) != len(known):
            raise WorkflowValidationError("workflow contains a cycle")
        return order


def parse_workflow(data: Mapping[str, Any]) -> WorkflowDefinition:
    """Validate and build a workflow definition from JSON-like data."""
    workflow_id = data.get("id")
    if not isinstance(workflow_id, str) or not workflow_id:
        raise WorkflowValidationError("workflow is missing a non-empty 'id'")

    raw_nodes = data.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise WorkflowValidationError("workflow must contain a non-empty 'nodes' list")

    nodes: list[WorkflowNode] = []
    seen: set[str] = set()
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            raise WorkflowValidationError("every node must be an object")
        node_id = raw.get("id")
        if not isinstance(node_id, str) or not node_id:
            raise WorkflowValidationError("every node needs a non-empty string 'id'")
        if node_id in seen:
            raise WorkflowValidationError(f"duplicate node id: {node_id!r}")
        seen.add(node_id)

        engine = raw.get("engine")
        if not isinstance(engine, str) or not engine:
            raise WorkflowValidationError(f"node {node_id!r} needs a non-empty 'engine'")

        inputs_raw = raw.get("inputs", [])
        if not isinstance(inputs_raw, list) or not all(isinstance(i, str) for i in inputs_raw):
            raise WorkflowValidationError(f"node {node_id!r} 'inputs' must be a list of strings")

        params = raw.get("params", {})
        if not isinstance(params, dict):
            raise WorkflowValidationError(f"node {node_id!r} 'params' must be an object")

        attempts = raw.get("max_attempts", 1)
        if not isinstance(attempts, int) or attempts < 1:
            raise WorkflowValidationError(f"node {node_id!r} 'max_attempts' must be >= 1")

        nodes.append(
            WorkflowNode(
                id=node_id,
                engine=engine,
                inputs=tuple(inputs_raw),
                params=dict(params),
                approval_required=bool(raw.get("approval_required", False)),
                max_attempts=attempts,
            )
        )

    definition = WorkflowDefinition(
        id=workflow_id,
        mode=str(data.get("mode", "assisted")),
        nodes=tuple(nodes),
    )
    definition.topological_order()  # validates acyclicity
    return definition


@dataclass
class NodeRun:
    node_id: str
    status: NodeStatus = NodeStatus.PENDING
    attempts: int = 0
    result: EngineResult | None = None
    error: str | None = None


@dataclass
class WorkflowRun:
    definition: WorkflowDefinition
    status: RunStatus
    node_runs: dict[str, NodeRun]
    outputs: dict[str, EngineResult] = field(default_factory=dict)
    error: str | None = None


class WorkflowEngine:
    """Executes workflow definitions over a fixed set of engines."""

    def __init__(self, engines: Mapping[str, Engine]) -> None:
        self._engines = dict(engines)

    async def execute(
        self,
        definition: WorkflowDefinition,
        *,
        project_id: str = "project",
        job_id: str | None = None,
        source_inputs: Mapping[str, EngineResult] | None = None,
        skip: Sequence[str] = (),
        approve: Callable[[str], bool] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
    ) -> WorkflowRun:
        job_id = job_id or f"job-{uuid.uuid4().hex}"
        sources = dict(source_inputs or {})
        skip_set = set(skip)
        nodes = definition.by_id()
        node_runs = {node_id: NodeRun(node_id=node_id) for node_id in nodes}
        outputs: dict[str, EngineResult] = {}

        def cancelled() -> bool:
            return bool(cancel_requested and cancel_requested())

        for node_id in definition.topological_order():
            node = nodes[node_id]
            state = node_runs[node_id]

            if cancelled():
                return WorkflowRun(definition, RunStatus.CANCELLED, node_runs, outputs)

            if node_id in skip_set:
                state.status = NodeStatus.SKIPPED
                continue

            resolved: dict[str, EngineResult] = {}
            blocked = False
            for name in node.inputs:
                if name in outputs:
                    resolved[name] = outputs[name]
                elif name in sources:
                    resolved[name] = sources[name]
                elif name in node_runs:
                    blocked = True  # dependency was skipped (or has no output)
                else:
                    state.status = NodeStatus.FAILED
                    state.error = f"missing source input: {name!r}"
                    return WorkflowRun(
                        definition, RunStatus.FAILED, node_runs, outputs, state.error
                    )
            if blocked:
                state.status = NodeStatus.SKIPPED
                continue

            if node.approval_required:
                if approve is None:
                    state.status = NodeStatus.AWAITING_APPROVAL
                    return WorkflowRun(definition, RunStatus.PAUSED, node_runs, outputs)
                if not approve(node.id):
                    state.status = NodeStatus.REJECTED
                    return WorkflowRun(
                        definition,
                        RunStatus.PAUSED,
                        node_runs,
                        outputs,
                        f"node {node.id!r} rejected by user",
                    )

            engine = self._engines.get(node.engine)
            if engine is None:
                state.status = NodeStatus.FAILED
                state.error = f"engine not registered: {node.engine!r}"
                return WorkflowRun(definition, RunStatus.FAILED, node_runs, outputs, state.error)

            params = dict(node.params)
            params["inputs"] = {name: result.output for name, result in resolved.items()}
            context = EngineContext(
                project_id=project_id,
                job_id=job_id,
                node_id=node.id,
                input_asset_id=node.inputs[0] if node.inputs else node.id,
                cancellation_requested=cancelled(),
            )

            last_error: str | None = None
            for attempt in range(1, node.max_attempts + 1):
                state.attempts = attempt
                state.status = NodeStatus.RUNNING
                try:
                    result = await engine.execute(context, params)
                except Exception as exc:  # noqa: BLE001 - engine boundary
                    last_error = str(exc)
                    continue
                if result.success:
                    state.result = result
                    state.status = NodeStatus.COMPLETED
                    outputs[node.id] = result
                    last_error = None
                    break
                last_error = "; ".join(result.warnings) or "engine returned failure"

            if state.status != NodeStatus.COMPLETED:
                state.status = NodeStatus.FAILED
                state.error = last_error
                return WorkflowRun(
                    definition,
                    RunStatus.FAILED,
                    node_runs,
                    outputs,
                    f"node {node.id!r} failed: {last_error}",
                )

        return WorkflowRun(definition, RunStatus.COMPLETED, node_runs, outputs)
