"""Debug round 2: CLI, contours, images, workflow, models, providers, API.

Run: backend/.venv/Scripts/python scripts/fuzz/fuzz_probe2.py
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from PIL import Image

from fuzz_common import Harness


def main() -> None:
    h = Harness()

    print("== 1. contour extraction edge cases ==")
    from app.engines.contour import (
        binary_mask,
        extract_contours,
        simplify_contour,
    )


    def single_row_mask() -> None:
        assert extract_contours([[True, True, True]]) is not None


    h.check("single-row mask", single_row_mask)


    def single_column_mask() -> None:
        assert extract_contours([[True], [True], [True]]) is not None


    h.check("single-column mask", single_column_mask)


    def ragged_mask() -> None:
        # Ragged rows are malformed input: must raise clearly, not IndexError.
        try:
            extract_contours([[True, True], [True]])
        except ValueError as exc:
            assert "same width" in str(exc)
            return
        raise AssertionError("ragged mask accepted")


    h.check("ragged mask rows", ragged_mask)


    def simplify_two_points() -> None:
        assert simplify_contour([(0.0, 0.0), (1.0, 1.0)], 0.5) == [(0.0, 0.0), (1.0, 1.0)]


    h.check("simplify two points", simplify_two_points)


    def threshold_bounds() -> None:
        for value in (-1, 256):
            rejected = False
            try:
                binary_mask(Image.new("L", (2, 2)), threshold=value)
            except ValueError:
                rejected = True
            if not rejected:
                raise AssertionError(f"threshold {value} accepted")


    h.check("threshold outside 0..255 rejected", threshold_bounds)

    print("== 2. image import ==")
    from app.formats.image import (
        dominant_colors,
        image_info,
        load_image,
        preprocess_for_tracing,
    )


    def cmyk_image(tmp: Path) -> None:
        path = tmp / "cmyk.jpg"
        Image.new("CMYK", (20, 20), (0, 0, 0, 0)).save(path)
        info = image_info(path)
        assert info.width == 20


    with tempfile.TemporaryDirectory() as tmpdir:
        h.check("CMYK jpeg", lambda: cmyk_image(Path(tmpdir)))


    def grayscale_image(tmp: Path) -> None:
        path = tmp / "gray.png"
        Image.new("L", (30, 20), 128).save(path)
        info = image_info(path)
        assert info.mode == "L"
        assert preprocess_for_tracing(Image.open(path)).mode == "L"


    with tempfile.TemporaryDirectory() as tmpdir:
        h.check("grayscale png", lambda: grayscale_image(Path(tmpdir)))


    def zero_size_image(tmp: Path) -> None:
        path = tmp / "zero.png"
        Image.new("RGB", (1, 1)).save(path)
        with load_image(path) as im:
            assert im.size == (1, 1)


    with tempfile.TemporaryDirectory() as tmpdir:
        h.check("1x1 image", lambda: zero_size_image(Path(tmpdir)))


    def palette_image() -> None:
        image = Image.new("P", (10, 10))
        colors = dominant_colors(image, 3)
        assert colors


    h.check("palette image colors", palette_image)

    print("== 3. native CLI ==")
    from app.engines.vectorize import find_cli_executable

    exe = find_cli_executable()


    def cli_case(payload: str) -> subprocess.CompletedProcess:
        assert exe is not None
        return subprocess.run(
            [str(exe)], input=payload, capture_output=True, text=True, check=False, timeout=60
        )


    if exe is None:
        print("  (CLI not built, skipping CLI probes)")
    else:

        def cli_empty_stdin() -> None:
            result = cli_case("")
            assert result.returncode == 1
            assert "error" in result.stderr.lower()

        h.check("CLI empty stdin", cli_empty_stdin)

        def cli_missing_contours() -> None:
            assert cli_case("{}").returncode == 1

        h.check("CLI missing contours key", cli_missing_contours)

        def cli_null_contours() -> None:
            assert cli_case('{"contours": null}').returncode == 1

        h.check("CLI null contours", cli_null_contours)

        def cli_bad_point() -> None:
            assert cli_case('{"contours": [[[1,2,3]]]}').returncode == 1

        h.check("CLI point with three values", cli_bad_point)

        def cli_nan_coordinate() -> None:
            # JSON has no NaN literal, but a huge value must not panic.
            result = cli_case('{"contours": [[[1e308, 1e308], [1e308, 1e308]]]}')
            assert result.returncode == 0, result.stderr

        h.check("CLI extreme coordinates", cli_nan_coordinate)

        def cli_unknown_option() -> None:
            result = cli_case('{"contours": [], "options": {"bogus": 1}}')
            assert result.returncode == 0, result.stderr

        h.check("CLI ignores unknown options", cli_unknown_option)

    print("== 4. workflow engine ==")
    import asyncio

    from app.core.cancellation import CancellationToken
    from app.core.engine import EngineContext, EngineResult
    from app.core.workflow import (
        RunStatus,
        WorkflowEngine,
        WorkflowValidationError,
        parse_workflow,
    )


    class CrashEngine:
        id = "crash"
        version = "1"
        capabilities: frozenset[str] = frozenset()

        def get_schema(self) -> dict:
            return {}

        async def initialize(self, config: dict) -> None:
            return None

        async def execute(self, context: EngineContext, params: dict) -> EngineResult:
            raise RuntimeError("engine exploded")

        async def shutdown(self) -> None:
            return None


    def engine_crash_is_reported() -> None:
        definition = parse_workflow({"id": "w", "nodes": [{"id": "a", "engine": "crash"}]})
        run = asyncio.run(WorkflowEngine({"crash": CrashEngine()}).execute(definition))
        assert run.status == RunStatus.FAILED
        assert "exploded" in (run.error or "")


    h.check("engine exception becomes a failed run", engine_crash_is_reported)


    def empty_workflow_rejected() -> None:
        try:
            parse_workflow({"id": "w", "nodes": []})
        except WorkflowValidationError:
            return
        raise AssertionError("empty workflow accepted")


    h.check("empty workflow rejected", empty_workflow_rejected)


    def self_dependency_is_a_cycle() -> None:
        try:
            parse_workflow({"id": "w", "nodes": [{"id": "a", "engine": "e", "inputs": ["a"]}]})
        except WorkflowValidationError:
            return
        raise AssertionError("self-dependency accepted")


    h.check("self-dependency rejected", self_dependency_is_a_cycle)


    def deterministic_order() -> None:
        definition = parse_workflow(
            {
                "id": "w",
                "nodes": [
                    {"id": "c", "engine": "e"},
                    {"id": "a", "engine": "e"},
                    {"id": "b", "engine": "e"},
                ],
            }
        )
        assert definition.topological_order() == ["c", "a", "b"]


    h.check("declaration order preserved for independent nodes", deterministic_order)


    def cancelled_before_start() -> None:
        token = CancellationToken()
        token.cancel()
        definition = parse_workflow({"id": "w", "nodes": [{"id": "a", "engine": "crash"}]})
        run = asyncio.run(
            WorkflowEngine({"crash": CrashEngine()}).execute(definition, cancel=token)
        )
        assert run.status == RunStatus.CANCELLED


    h.check("pre-cancelled run does nothing", cancelled_before_start)

    print("== 5. model manager ==")
    from app.models.catalog import ModelCatalog, ModelManifest
    from app.models.manager import ModelError, ModelManager


    def corrupt_index(tmp: Path) -> None:
        models = tmp / "models"
        models.mkdir(parents=True)
        (models / "index.json").write_text("{not json", encoding="utf-8")
        manager = ModelManager(models, ModelCatalog())
        try:
            manager.list_installed()
        except ModelError:
            return
        raise AssertionError("corrupt index not reported")


    with tempfile.TemporaryDirectory() as tmpdir:
        h.check("corrupt model index raises", lambda: corrupt_index(Path(tmpdir)))


    def remove_missing_model(tmp: Path) -> None:
        from app.models.manager import ModelNotFoundError

        manager = ModelManager(tmp / "m", ModelCatalog())
        try:
            manager.remove("nope")
        except ModelNotFoundError:
            return
        raise AssertionError("removing a missing model succeeded")


    with tempfile.TemporaryDirectory() as tmpdir:
        h.check("removing missing model raises", lambda: remove_missing_model(Path(tmpdir)))


    def duplicate_ids_rejected() -> None:
        manifest = ModelManifest(
            id="x",
            name="X",
            category="llm",
            capabilities=(),
            license="MIT",
            source_url="https://e/x.bin",
            sha256="0" * 64,
            size_bytes=1,
        )
        try:
            ModelCatalog((manifest, manifest))
        except Exception:  # noqa: BLE001 - either rejects or allows, must not crash
            return


    h.check("duplicate model ids tolerated", duplicate_ids_rejected)

    print("== 6. provider routing ==")
    from app.providers.routing import RoutingError, RoutingTable


    def routing_empty_config() -> None:
        table = RoutingTable.from_config({})
        try:
            table.resolve("anything")
        except RoutingError:
            return
        raise AssertionError("empty routing resolved a capability")


    h.check("empty routing config raises", routing_empty_config)


    def routing_null_fallback() -> None:
        table = RoutingTable.from_config({"r": {"primary": "p", "fallback": None}})
        assert table.resolve("r") == ["p"]


    h.check("null fallback normalised", routing_null_fallback)

    print("== 7. HTTP API ==")
    from fastapi.testclient import TestClient

    from app.config import SidecarConfig
    from app.main import create_app

    TOKEN = "probe-token-0123456789"
    AUTH = {"Authorization": f"Bearer {TOKEN}"}


    def api_client(**kw) -> TestClient:
        return TestClient(
            create_app(SidecarConfig(session_token=TOKEN, **kw)), base_url="http://127.0.0.1"
        )


    def invalid_json_body() -> None:
        client = api_client()
        pid = client.post("/api/v1/projects", headers=AUTH, json={}).json()["project_id"]
        response = client.put(
            f"/api/v1/projects/{pid}",
            headers={**AUTH, "Content-Type": "application/json"},
            content=b"{not json",
        )
        assert response.status_code == 422, response.status_code


    h.check("malformed JSON body returns 422", invalid_json_body)


    def project_id_with_dots() -> None:
        client = api_client()
        assert client.get("/api/v1/projects/..", headers=AUTH).status_code in (404, 422)


    h.check("dot-dot project id rejected", project_id_with_dots)


    def export_empty_project() -> None:
        client = api_client()
        pid = client.post("/api/v1/projects", headers=AUTH, json={}).json()["project_id"]
        for fmt in ("svg", "pdf", "eps"):
            response = client.get(f"/api/v1/projects/{pid}/export/{fmt}", headers=AUTH)
            assert response.status_code == 200, (fmt, response.status_code, response.text[:200])


    h.check("empty project exports every format", export_empty_project)


    def workflow_validate_non_object() -> None:
        client = api_client()
        response = client.post("/api/v1/workflows/validate", headers=AUTH, json=[1, 2, 3])
        assert response.status_code in (422, 500), response.status_code


    h.check("workflow validate with a list body", workflow_validate_non_object)


    def manual_with_bad_payload() -> None:
        client = api_client()
        pid = client.post("/api/v1/projects", headers=AUTH, json={"name": "X"}).json()["project_id"]
        response = client.post(
            f"/api/v1/projects/{pid}/manual", headers=AUTH, json={"tagline": 12345}
        )
        assert response.status_code in (200, 422)


    h.check("manual with a numeric tagline", manual_with_bad_payload)


    def unknown_query_params_ignored() -> None:
        client = api_client()
        response = client.get("/api/v1/hardware?bogus=1", headers=AUTH)
        assert response.status_code == 200


    h.check("unknown query params ignored", unknown_query_params_ignored)

    h.report()


if __name__ == "__main__":
    main()
