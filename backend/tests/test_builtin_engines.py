"""Built-in engine registry adapters: real entries, real execution."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.core.engine import EngineContext
from app.core.registry import EngineMetadata, EngineRegistry
from app.engines.builtin import BUILTIN_ENGINES, register_builtin_engines


def run(coroutine):
    return asyncio.run(coroutine)


class TestRegistration:
    def test_registers_every_builtin_once(self) -> None:
        registry = EngineRegistry()
        register_builtin_engines(registry)
        register_builtin_engines(registry)  # idempotent: every app calls it
        entries = {entry.id: entry for entry in registry.summaries()}
        assert set(entries) == {metadata.id for _, metadata in BUILTIN_ENGINES}
        assert entries["geometry.color_trace"].capabilities == ["vector.color"]
        assert entries["vision.ocr"].category == "vision"

    def test_duplicate_registration_of_another_engine_raises(self) -> None:
        registry = EngineRegistry()
        engine, metadata = BUILTIN_ENGINES[0]
        registry.register(engine, metadata)
        with pytest.raises(ValueError):
            registry.register(engine, EngineMetadata(id=metadata.id, category="x"))

    def test_metadata_id_must_match_the_engine(self) -> None:
        registry = EngineRegistry()
        engine, _metadata = BUILTIN_ENGINES[0]
        with pytest.raises(ValueError, match="does not match engine id"):
            registry.register(engine, EngineMetadata(id="some.other.engine", category="x"))


@pytest.fixture
def logo(tmp_path: Path) -> Path:
    path = tmp_path / "logo.png"
    image = Image.new("RGB", (80, 80), (255, 255, 255))
    ImageDraw.Draw(image).rectangle([20, 20, 60, 60], fill=(200, 30, 30))
    image.save(path)
    return path


def context(image: Path) -> EngineContext:
    return EngineContext(
        project_id="p",
        job_id="j",
        input_asset_id="a",
        inputs={"image_path": str(image)},
    )


class TestExecution:
    def test_contour_engine_runs(self, logo: Path) -> None:
        engine = EngineRegistry()
        register_builtin_engines(engine)
        adapter = engine.get("vision.raster_contours")
        assert adapter is not None
        result = run(adapter.execute(context(logo), {"min_area": 1.0}))
        assert result.success
        assert result.metrics["count"] >= 1

    def test_colour_trace_engine_runs(self, logo: Path) -> None:
        engine = EngineRegistry()
        register_builtin_engines(engine)
        adapter = engine.get("geometry.color_trace")
        assert adapter is not None
        result = run(adapter.execute(context(logo), {"colors": 4}))
        assert result.success
        assert result.output["svg"].startswith("<svg")
        assert result.metrics["layers"] >= 1

    def test_missing_image_is_a_clear_error(self, tmp_path: Path) -> None:
        engine = EngineRegistry()
        register_builtin_engines(engine)
        adapter = engine.get("geometry.reconstruct")
        assert adapter is not None
        with pytest.raises(ValueError, match="image_path"):
            run(adapter.execute(context(tmp_path / "missing.png"), {}))

    def test_ocr_without_runtime_reports_a_warning(self, logo: Path, monkeypatch) -> None:
        from app.engines import ocr

        engine = EngineRegistry()
        register_builtin_engines(engine)
        adapter = engine.get("vision.ocr")
        assert adapter is not None
        monkeypatch.setattr(ocr.TesseractOcr, "is_available", lambda self: False)
        result = run(adapter.execute(context(logo), {}))
        assert not result.success
        assert result.warnings

    def test_schema_is_json_serializable(self) -> None:
        import json

        for _, metadata in BUILTIN_ENGINES:
            registry = EngineRegistry()
            register_builtin_engines(registry)
            engine = registry.get(metadata.id)
            assert engine is not None
            json.dumps(engine.get_schema())
