"""Workflow engine tests: validation, DAG execution, skip, retry, approval, cancel."""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar

import pytest

from app.core.cancellation import CancellationToken, CancelledError
from app.core.engine import EngineContext, EngineResult
from app.core.workflow import (
    NodeStatus,
    RunStatus,
    WorkflowEngine,
    WorkflowValidationError,
    parse_workflow,
)


class FakeEngine:
    id = "fake.echo"
    version = "0.1.0"
    capabilities: ClassVar[set[str]] = {"echo"}

    def __init__(self, fail_times: int = 0) -> None:
        self.calls: list[str] = []
        self.fail_times = fail_times

    def get_schema(self) -> dict[str, Any]:
        return {}

    async def initialize(self, config: dict[str, Any]) -> None:
        return None

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        self.calls.append(context.node_id)
        if self.fail_times > 0:
            self.fail_times -= 1
            return EngineResult(success=False, warnings=["transient failure"])
        return EngineResult(
            success=True,
            output={"echo": {name: result.output for name, result in context.inputs.items()}},
        )

    async def shutdown(self) -> None:
        return None


def linear_definition() -> dict[str, Any]:
    return {
        "id": "linear",
        "mode": "assisted",
        "nodes": [
            {"id": "a", "engine": "fake.echo"},
            {"id": "b", "engine": "fake.echo", "inputs": ["a"]},
            {"id": "c", "engine": "fake.echo", "inputs": ["b"]},
        ],
    }


def run(coro):
    return asyncio.run(coro)


class TestValidation:
    def test_shared_example_workflow_parses(self) -> None:
        definition = parse_workflow(
            {
                "id": "logo-reconstruction-v1",
                "mode": "assisted",
                "nodes": [
                    {"id": "analysis", "engine": "vision.image_analysis", "inputs": ["source_image"]},
                    {"id": "segmentation", "engine": "vision.segmentation", "inputs": ["analysis"]},
                    {
                        "id": "geometry",
                        "engine": "geometry.reconstruction",
                        "inputs": ["segmentation"],
                        "approval_required": True,
                    },
                    {"id": "export", "engine": "export.svg", "inputs": ["geometry"]},
                ],
            }
        )
        assert definition.topological_order() == [
            "analysis",
            "segmentation",
            "geometry",
            "export",
        ]

    def test_duplicate_ids_rejected(self) -> None:
        with pytest.raises(WorkflowValidationError):
            parse_workflow(
                {
                    "id": "dup",
                    "nodes": [
                        {"id": "a", "engine": "e"},
                        {"id": "a", "engine": "e"},
                    ],
                }
            )

    def test_cycle_rejected(self) -> None:
        with pytest.raises(WorkflowValidationError):
            parse_workflow(
                {
                    "id": "cyclic",
                    "nodes": [
                        {"id": "a", "engine": "e", "inputs": ["b"]},
                        {"id": "b", "engine": "e", "inputs": ["a"]},
                    ],
                }
            )

    def test_empty_nodes_rejected(self) -> None:
        with pytest.raises(WorkflowValidationError):
            parse_workflow({"id": "empty", "nodes": []})


class TestExecution:
    def test_linear_pipeline_runs_in_order_and_passes_outputs(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        result = run(workflow.execute(parse_workflow(linear_definition())))

        assert result.status == RunStatus.COMPLETED
        assert engine.calls == ["a", "b", "c"]
        assert result.outputs["c"].output == {"echo": {"b": {"echo": {"a": {"echo": {}}}}}}

    def test_skip_cascades_to_dependents(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        result = run(workflow.execute(parse_workflow(linear_definition()), skip={"b"}))

        assert result.status == RunStatus.COMPLETED
        assert result.node_runs["a"].status == NodeStatus.COMPLETED
        assert result.node_runs["b"].status == NodeStatus.SKIPPED
        assert result.node_runs["c"].status == NodeStatus.SKIPPED
        assert engine.calls == ["a"]

    def test_retry_succeeds_after_transient_failure(self) -> None:
        engine = FakeEngine(fail_times=1)
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "retry", "nodes": [{"id": "a", "engine": "fake.echo", "max_attempts": 2}]}
        )
        result = run(workflow.execute(definition))

        assert result.status == RunStatus.COMPLETED
        assert result.node_runs["a"].attempts == 2

    def test_failure_stops_the_run(self) -> None:
        engine = FakeEngine(fail_times=5)
        workflow = WorkflowEngine({"fake.echo": engine})
        result = run(workflow.execute(parse_workflow(linear_definition())))

        assert result.status == RunStatus.FAILED
        assert result.node_runs["a"].status == NodeStatus.FAILED
        assert "transient failure" in (result.error or "")

    def test_approval_gate_pauses_without_callback(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "gate", "nodes": [{"id": "a", "engine": "fake.echo", "approval_required": True}]}
        )
        result = run(workflow.execute(definition))

        assert result.status == RunStatus.PAUSED
        assert result.node_runs["a"].status == NodeStatus.AWAITING_APPROVAL
        assert engine.calls == []

    def test_approval_accepted_continues(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "gate", "nodes": [{"id": "a", "engine": "fake.echo", "approval_required": True}]}
        )
        result = run(workflow.execute(definition, approve=lambda node_id: True))

        assert result.status == RunStatus.COMPLETED
        assert engine.calls == ["a"]

    def test_approval_rejected_pauses(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "gate", "nodes": [{"id": "a", "engine": "fake.echo", "approval_required": True}]}
        )
        result = run(workflow.execute(definition, approve=lambda node_id: False))

        assert result.status == RunStatus.PAUSED
        assert result.node_runs["a"].status == NodeStatus.REJECTED
        assert engine.calls == []

    def test_cancel_stops_before_next_node(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        token = CancellationToken()

        original_execute = engine.execute

        async def cancelling_execute(context, params):
            result = await original_execute(context, params)
            token.cancel()  # request cancellation after the first node
            return result

        engine.execute = cancelling_execute  # type: ignore[method-assign]
        result = run(workflow.execute(parse_workflow(linear_definition()), cancel=token))

        assert result.status == RunStatus.CANCELLED
        assert engine.calls == ["a"]

    def test_pre_cancelled_token_runs_nothing(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        token = CancellationToken()
        token.cancel()

        result = run(workflow.execute(parse_workflow(linear_definition()), cancel=token))

        assert result.status == RunStatus.CANCELLED
        assert engine.calls == []

    def test_cancellation_token_check_raises(self) -> None:
        token = CancellationToken()
        token.check()  # not cancelled: no-op
        token.cancel()
        with pytest.raises(CancelledError):
            token.check()

    def test_missing_source_input_fails_node(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "src", "nodes": [{"id": "a", "engine": "fake.echo", "inputs": ["source_image"]}]}
        )
        result = run(workflow.execute(definition))

        assert result.status == RunStatus.FAILED
        assert "missing source input" in (result.error or "")

    def test_source_input_can_be_provided(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(
            {"id": "src", "nodes": [{"id": "a", "engine": "fake.echo", "inputs": ["source_image"]}]}
        )
        source = EngineResult(success=True, output={"image": "original.png"})
        result = run(workflow.execute(definition, source_inputs={"source_image": source}))

        assert result.status == RunStatus.COMPLETED
        assert result.outputs["a"].output == {"echo": {"source_image": {"image": "original.png"}}}

    def test_unknown_engine_fails_node(self) -> None:
        workflow = WorkflowEngine({})
        result = run(workflow.execute(parse_workflow(linear_definition())))

        assert result.status == RunStatus.FAILED
        assert "engine not registered" in (result.node_runs["a"].error or "")

    def test_resume_seeds_completed_outputs_without_rerunning_them(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        definition = parse_workflow(linear_definition())
        seeded = EngineResult(success=True, output={"checkpoint": "a"})

        result = run(workflow.execute(definition, resume={"a": seeded}))

        assert result.status == RunStatus.COMPLETED
        assert engine.calls == ["b", "c"]
        assert result.node_runs["a"].status == NodeStatus.COMPLETED
        assert result.node_runs["a"].result is seeded
        assert result.outputs["a"] is seeded
        assert result.outputs["b"].output == {"echo": {"a": {"checkpoint": "a"}}}

    def test_events_report_progress_and_completion(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})
        events: list[dict[str, Any]] = []

        result = run(
            workflow.execute(parse_workflow(linear_definition()), on_event=events.append)
        )

        assert result.status == RunStatus.COMPLETED
        types = [event["type"] for event in events]
        assert types[0] == "run_started"
        assert types[-1] == "run_finished"
        assert types.count("node_started") == 3
        assert types.count("node_completed") == 3
        assert events[-1]["status"] == "completed"

    def test_observer_errors_do_not_break_the_run(self) -> None:
        engine = FakeEngine()
        workflow = WorkflowEngine({"fake.echo": engine})

        def broken_observer(event: dict[str, Any]) -> None:
            raise RuntimeError("observer down")

        result = run(
            workflow.execute(parse_workflow(linear_definition()), on_event=broken_observer)
        )

        assert result.status == RunStatus.COMPLETED

    def test_worker_hint_is_parsed_and_validated(self) -> None:
        definition = parse_workflow(
            {
                "id": "workers",
                "nodes": [
                    {"id": "a", "engine": "fake.echo", "worker": "gpu"},
                    {"id": "b", "engine": "fake.echo", "worker": "export"},
                ],
            }
        )
        assert [node.worker for node in definition.nodes] == ["gpu", "export"]

        with pytest.raises(WorkflowValidationError, match="worker"):
            parse_workflow(
                {"id": "bad", "nodes": [{"id": "a", "engine": "fake.echo", "worker": "quantum"}]}
            )
