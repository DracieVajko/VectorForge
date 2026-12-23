"""CLI bridge tests: request building, response parsing, failure modes."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from app.engines.vectorize import (
    VectorizeError,
    find_cli_executable,
    reconstruct_contours,
)

CANNED = json.dumps(
    {
        "results": [
            {"method": "circle", "svg": '<circle cx="10" cy="10" r="5" />', "points": 24},
            {"method": "polygon", "svg": '<polygon points="0,0 1,0 1,1" />', "points": 12},
        ],
        "summary": {"total": 2, "circle": 1, "polygon": 1},
    }
)


def completed(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class FakeRunner:
    def __init__(self, result: subprocess.CompletedProcess) -> None:
        self.result = result
        self.calls: list[tuple[list[str], str]] = []

    def __call__(self, args, stdin: str) -> subprocess.CompletedProcess:
        self.calls.append((list(args), stdin))
        return self.result


class TestReconstructContours:
    def test_parses_results_and_summary(self) -> None:
        runner = FakeRunner(completed(stdout=CANNED))
        batch = reconstruct_contours(
            [[[0, 0], [1, 0], [1, 1]]], executable="vectorforge", runner=runner
        )

        assert [r.method for r in batch.results] == ["circle", "polygon"]
        assert batch.results[0].svg.startswith("<circle")
        assert batch.results[1].points == 12
        assert batch.summary["total"] == 2

    def test_request_contains_contours_and_options(self) -> None:
        runner = FakeRunner(completed(stdout=CANNED))
        reconstruct_contours(
            [[[1.5, 2.5], [3, 4]]],
            options={"tolerance": 0.25},
            executable="vectorforge",
            runner=runner,
        )

        args, stdin = runner.calls[0]
        assert args == ["vectorforge"]
        payload = json.loads(stdin)
        assert payload["contours"] == [[[1.5, 2.5], [3.0, 4.0]]]
        assert payload["options"] == {"tolerance": 0.25}

    def test_nonzero_exit_raises(self) -> None:
        runner = FakeRunner(completed(returncode=1, stderr="boom"))
        with pytest.raises(VectorizeError, match="boom"):
            reconstruct_contours([], executable="vectorforge", runner=runner)

    def test_invalid_json_raises(self) -> None:
        runner = FakeRunner(completed(stdout="not json"))
        with pytest.raises(VectorizeError):
            reconstruct_contours([], executable="vectorforge", runner=runner)

    def test_unexpected_payload_raises(self) -> None:
        runner = FakeRunner(completed(stdout='{"results": [{}], "summary": {}}'))
        with pytest.raises(VectorizeError):
            reconstruct_contours([], executable="vectorforge", runner=runner)

    def test_missing_cli_raises_clear_error(self, monkeypatch) -> None:
        import app.engines.vectorize as module

        monkeypatch.setattr(module, "find_cli_executable", lambda: None)
        with pytest.raises(VectorizeError, match="not found"):
            reconstruct_contours([[[0.0, 0.0]]])

    def test_default_runner_passes_a_timeout(self, monkeypatch) -> None:
        import app.engines.vectorize as module

        recorded: dict[str, object] = {}

        def fake_run(args, **kwargs):
            recorded.update(kwargs)
            return completed(stdout=CANNED)

        monkeypatch.setattr(module.subprocess, "run", fake_run)
        reconstruct_contours([[[0.0, 0.0]]], executable="vectorforge")
        assert recorded["timeout"] == module.CLI_TIMEOUT_SECONDS

    def test_cli_timeout_raises_clear_error(self) -> None:
        import app.engines.vectorize as module

        def timeout_runner(args, stdin):
            raise subprocess.TimeoutExpired(args, module.CLI_TIMEOUT_SECONDS)

        with pytest.raises(VectorizeError, match="timed out"):
            reconstruct_contours([], executable="vectorforge", runner=timeout_runner)


@pytest.mark.requires_cli
class TestAgainstRealCli:
    def test_circle_contour_is_reconstructed(self) -> None:
        import math

        contour = [[10 + 5 * math.cos(t / 48 * 2 * math.pi), 10 + 5 * math.sin(t / 48 * 2 * math.pi)] for t in range(48)]
        contour.append(contour[0])

        batch = reconstruct_contours([contour])

        assert batch.results[0].method == "circle"
        assert batch.results[0].svg.startswith("<circle")

    def test_cli_path_is_a_file(self) -> None:
        executable = find_cli_executable()
        assert executable is not None and Path(executable).is_file()


class TestFindCliExecutable:
    def test_frozen_sidecar_finds_the_cli_next_to_itself(self, tmp_path, monkeypatch) -> None:
        import sys

        suffix = ".exe" if sys.platform == "win32" else ""
        cli = tmp_path / f"vectorforge{suffix}"
        cli.write_bytes(b"")
        monkeypatch.delenv("VECTORFORGE_CLI", raising=False)
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / f"vectorforge-sidecar{suffix}"))

        assert find_cli_executable() == cli

    def test_frozen_sidecar_without_a_sibling_cli_returns_none(self, tmp_path, monkeypatch) -> None:
        import sys

        monkeypatch.delenv("VECTORFORGE_CLI", raising=False)
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "vectorforge-sidecar"))

        assert find_cli_executable() is None

    def test_env_override_wins(self, tmp_path, monkeypatch) -> None:
        cli = tmp_path / "custom-vectorforge"
        cli.write_bytes(b"")
        monkeypatch.setenv("VECTORFORGE_CLI", str(cli))

        assert find_cli_executable() == cli

    def test_env_override_to_missing_file_returns_none(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setenv("VECTORFORGE_CLI", str(tmp_path / "missing"))

        assert find_cli_executable() is None
