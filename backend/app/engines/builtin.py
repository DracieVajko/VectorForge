"""Built-in engine adapters for the orchestration registry.

The pipeline modules (contour extraction, colour tracing, mono reconstruction,
OCR, typography) are plain functions. These adapters expose them through the
:class:`app.core.engine.Engine` contract so the orchestrator and the UI can
discover them at ``/api/v1/engines`` and a workflow node can call them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from app import __version__
from app.core.engine import EngineContext, EngineResult
from app.core.registry import EngineMetadata, EngineRegistry

VERSION = __version__


class _PathEngine:
    """Base adapter: takes an image path from inputs, params override options."""

    id = ""
    version = VERSION
    capabilities: ClassVar[set[str]] = set()
    category = "geometry"

    def get_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    async def initialize(self, config: dict[str, Any]) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    def _path(self, context: EngineContext) -> Path:
        # Upstream workflow nodes arrive as results; a direct call passes a path.
        raw: Any = context.inputs.get("image_path")
        for upstream in context.inputs.values():
            if isinstance(upstream, EngineResult) and "image_path" in upstream.output:
                raw = upstream.output["image_path"]
        if not isinstance(raw, str) or not Path(raw).is_file():
            raise ValueError("engine input 'image_path' must be an existing file")
        return Path(raw)

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        raise NotImplementedError


class ContourEngine(_PathEngine):
    id = "vision.raster_contours"
    category = "vision"
    capabilities: ClassVar[set[str]] = {"mask.contours"}

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "threshold": {"type": "integer", "minimum": 0, "maximum": 255, "default": 128},
                "invert": {"type": ["boolean", "null"], "default": None},
                "max_side": {"type": "integer", "default": 2048},
                "min_area": {"type": "number", "default": 20.0},
            },
        }

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        from app.engines.contour import contours_from_image

        contours = contours_from_image(
            self._path(context),
            threshold=int(params.get("threshold", 128)),
            invert=params.get("invert"),
            max_side=int(params.get("max_side", 2048)),
            min_area=float(params.get("min_area", 20.0)),
        )
        return EngineResult(success=True, output={"contours": contours}, metrics={"count": len(contours)})


class ColorTraceEngine(_PathEngine):
    id = "geometry.color_trace"
    capabilities: ClassVar[set[str]] = {"vector.color"}

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "colors": {"type": "integer", "minimum": 2, "maximum": 64, "default": 16},
                "smoothing": {"type": ["number", "null"], "minimum": 0, "maximum": 1, "default": None},
                "transparent": {"type": "boolean", "default": False},
                "gradients": {"type": "boolean", "default": True},
                "centerline": {"type": "boolean", "default": False},
                "centerline_max_width": {"type": "number", "minimum": 0.001, "maximum": 0.5, "default": 0.04},
            },
        }

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        from app.engines.color_trace import ColorTraceOptions
        from app.engines.reconstruct import reconstruct_color_bytes

        result = reconstruct_color_bytes(
            self._path(context).read_bytes(),
            options=ColorTraceOptions(
                colors=int(params.get("colors", 16)),
                transparent=bool(params.get("transparent", False)),
                gradients=bool(params.get("gradients", True)),
                centerline=bool(params.get("centerline", False)),
                centerline_max_width=float(params.get("centerline_max_width", 0.04)),
            ),
            smoothing=params.get("smoothing"),
        )
        return EngineResult(
            success=True,
            output={"svg": result.svg},
            metrics={"layers": len(result.layers), "shapes": result.total_shapes},
        )


class MonoReconstructEngine(_PathEngine):
    id = "geometry.reconstruct"
    capabilities: ClassVar[set[str]] = {"vector.mono"}

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "fill": {"type": "boolean", "default": False},
                "smoothing": {"type": ["number", "null"], "minimum": 0, "maximum": 1, "default": None},
            },
        }

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        from app.engines.reconstruct import ReconstructionOptions, reconstruct_bytes

        result = reconstruct_bytes(
            self._path(context).read_bytes(),
            ReconstructionOptions(
                fill=bool(params.get("fill", False)),
                smoothing=params.get("smoothing"),
            ),
        )
        return EngineResult(
            success=True,
            output={"svg": result.svg},
            metrics={"contours": result.contour_count, "shapes": len(result.shapes)},
        )


class OcrEngine(_PathEngine):
    id = "vision.ocr"
    category = "vision"
    capabilities: ClassVar[set[str]] = {"text.regions"}

    def get_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        from app.engines.ocr import TesseractOcr

        engine = TesseractOcr()
        if not engine.is_available():
            return EngineResult(
                success=False,
                warnings=["OCR runtime (Tesseract) is not installed"],
            )
        regions = engine.recognize(self._path(context))
        return EngineResult(
            success=True,
            output={
                "regions": [
                    {
                        "text": region.text,
                        "x": region.x,
                        "y": region.y,
                        "width": region.width,
                        "height": region.height,
                        "confidence": region.confidence,
                    }
                    for region in regions
                ]
            },
            metrics={"count": len(regions)},
        )


class FontMatchEngine(_PathEngine):
    id = "typography.font_match"
    capabilities: ClassVar[set[str]] = {"typography.match"}

    def get_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "width": {"type": "number"},
                "height": {"type": "number"},
                "fonts": {"type": "array", "items": {"type": "string"}, "default": []},
            },
            "required": ["text", "width", "height"],
        }

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        from app.engines.typography import FontRegion, rank_fonts, system_font_paths

        region = FontRegion(
            text=str(params["text"]),
            width=float(params["width"]),
            height=float(params["height"]),
        )
        candidates = params.get("fonts") or [str(font) for font in system_font_paths()]
        ranked = rank_fonts(region, candidates)
        return EngineResult(
            success=bool(ranked),
            output={"fonts": [{"path": str(path), "score": score} for path, score in ranked[:5]]},
            metrics={"candidates": len(candidates)},
        )


BUILTIN_ENGINES: tuple[tuple[Any, EngineMetadata], ...] = (
    (
        ContourEngine(),
        EngineMetadata(
            id=ContourEngine.id,
            category="vision",
            capabilities=["mask.contours"],
        ),
    ),
    (
        ColorTraceEngine(),
        EngineMetadata(
            id=ColorTraceEngine.id,
            category="geometry",
            capabilities=["vector.color"],
        ),
    ),
    (
        MonoReconstructEngine(),
        EngineMetadata(
            id=MonoReconstructEngine.id,
            category="geometry",
            capabilities=["vector.mono"],
        ),
    ),
    (
        OcrEngine(),
        EngineMetadata(
            id=OcrEngine.id,
            category="vision",
            capabilities=["text.regions"],
        ),
    ),
    (
        FontMatchEngine(),
        EngineMetadata(
            id=FontMatchEngine.id,
            category="typography",
            capabilities=["typography.match"],
        ),
    ),
)


def register_builtin_engines(registry: EngineRegistry) -> None:
    """Register the built-in adapters once (safe to call from every app)."""
    for engine, metadata in BUILTIN_ENGINES:
        if registry.get(metadata.id) is None:
            registry.register(engine, metadata)
