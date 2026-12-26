"""Image -> vector reconstruction route."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI

from app.api.errors import ApiError, reconstruction_code
from app.api.schemas import (
    ColorLayerOut,
    ReconstructedShape,
    ReconstructRequest,
    ReconstructResponse,
)
from app.engines.color_trace import ColorTraceOptions, ColorTraceResult
from app.engines.ocr import TesseractOcr
from app.engines.reconstruct import (
    ReconstructionError,
    ReconstructionOptions,
    ReconstructionResult,
    decode_base64_image,
    reconstruct_base64,
    reconstruct_color_bytes,
)
from app.engines.vectorize import NativeOptions
from app.settings import EngineSettings


def _color_response(result: ColorTraceResult) -> ReconstructResponse:
    """Serialize a colour-trace result as the API response."""
    return ReconstructResponse(
        svg=result.svg,
        width=result.width,
        height=result.height,
        contour_count=sum(layer.rings for layer in result.layers),
        summary={"total": result.total_shapes, "layers": len(result.layers)},
        background=result.background,
        text=result.text_markup,
        shapes=[],
        mode="color",
        layers=[
            ColorLayerOut(
                color=layer.color,
                pixels=layer.pixels,
                rings=layer.rings,
                shapes=layer.shapes,
                path_data=layer.path_data,
                fill=layer.fill,
                defs=layer.defs,
                element=layer.element,
            )
            for layer in result.layers
        ],
    )


def _mono_response(result: ReconstructionResult) -> ReconstructResponse:
    """Serialize a mono reconstruction result as the API response."""
    return ReconstructResponse(
        svg=result.svg,
        width=result.width,
        height=result.height,
        contour_count=result.contour_count,
        summary=result.summary,
        shapes=[ReconstructedShape(**shape) for shape in result.shapes],
        mode="mono",
    )


def require_ocr(settings: EngineSettings, engine: TesseractOcr) -> None:
    """Refuse text recognition that is switched off or not installed."""
    if not settings.ocr_enabled:
        raise ApiError(403, "ocr_disabled", "text recognition is switched off in Settings")
    if not engine.is_available():
        raise ApiError(503, "ocr_missing", "OCR runtime (Tesseract) is not installed")


def run_reconstruction(
    payload: ReconstructRequest, settings: EngineSettings
) -> ReconstructResponse:
    """Reconstruct one picture; shared by the route and the background jobs."""
    if payload.mode not in ("mono", "color"):
        raise ApiError(422, "invalid", "mode must be 'mono' or 'color'")
    if payload.ocr_text:
        require_ocr(settings, TesseractOcr())
    try:
        if payload.mode == "color":
            colour_result = reconstruct_color_bytes(
                decode_base64_image(payload.image),
                options=ColorTraceOptions(
                    colors=payload.colors,
                    max_side=payload.max_side,
                    min_area=payload.min_area if "min_area" in payload.model_fields_set else 0.0,
                    min_area_ratio=payload.min_area_ratio,
                    simplify_tolerance=payload.simplify_tolerance,
                    merge_distance=payload.merge_distance,
                    denoise=payload.denoise,
                    transparent=payload.transparent_background,
                    gradients=payload.gradients,
                    centerline=payload.centerline,
                    centerline_max_width=payload.centerline_max_width,
                    min_color_share=payload.min_color_share,
                    native_options=NativeOptions(
                        tolerance=payload.tolerance,
                        corner_threshold=payload.corner_threshold,
                    ),
                ),
                smoothing=payload.smoothing,
                ocr_text=payload.ocr_text,
                ocr_min_confidence=settings.ocr_min_confidence,
                font_family=payload.font_family,
            )
            return _color_response(colour_result)
        mono_result = reconstruct_base64(
            payload.image,
            ReconstructionOptions(
                threshold=payload.threshold,
                invert=payload.invert,
                max_side=payload.max_side,
                min_area=payload.min_area,
                simplify_tolerance=payload.simplify_tolerance,
                tolerance=payload.tolerance,
                polygon_max_vertices=payload.polygon_max_vertices,
                fit_curves=payload.fit_curves,
                bezier_error=payload.bezier_error,
                corner_threshold=payload.corner_threshold,
                fill=payload.fill,
                fill_color=payload.fill_color,
                smoothing=payload.smoothing,
            ),
        )
    except ReconstructionError as exc:
        message = str(exc)
        raise ApiError(422, reconstruction_code(message), message) from exc
    return _mono_response(mono_result)


def register_reconstruct_routes(
    app: FastAPI, settings: Callable[[], EngineSettings]
) -> None:
    @app.post("/api/v1/reconstruct", response_model=ReconstructResponse)
    def reconstruct(payload: ReconstructRequest) -> ReconstructResponse:
        """Reconstruct editable vector geometry from an image.

        ``mode="mono"`` traces a single thresholded mask, which suits black
        and white artwork; ``mode="color"`` quantizes the image and traces
        every colour region, which keeps multi-colour logos intact.
        """
        return run_reconstruction(payload, settings())
