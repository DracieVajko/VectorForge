"""Image -> vector reconstruction route."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException

from app.api.schemas import (
    ColorLayerOut,
    ReconstructedShape,
    ReconstructRequest,
    ReconstructResponse,
)
from app.engines.color_trace import ColorTraceOptions
from app.engines.reconstruct import (
    ReconstructionError,
    ReconstructionOptions,
    decode_base64_image,
    reconstruct_base64,
    reconstruct_color_bytes,
)
from app.engines.vectorize import NativeOptions


def register_reconstruct_routes(app: FastAPI) -> None:
    @app.post("/api/v1/reconstruct", response_model=ReconstructResponse)
    def reconstruct(payload: ReconstructRequest) -> ReconstructResponse:
        """Image -> vector in one call.

        ``mode="mono"`` traces one binary mask (line art, outlines).
        ``mode="color"`` quantizes into palette layers and fills each one, which
        keeps the artwork's colours and produces far fewer, cleaner shapes.
        """
        if payload.mode not in ("mono", "color"):
            raise HTTPException(
                status_code=422, detail="mode must be 'mono' or 'color'"
            )
        try:
            if payload.mode == "color":
                colour_result = reconstruct_color_bytes(
                    decode_base64_image(payload.image),
                    options=ColorTraceOptions(
                        colors=payload.colors,
                        max_side=payload.max_side,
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
                    font_family=payload.font_family,
                )
                return ReconstructResponse(
                    svg=colour_result.svg,
                    width=colour_result.width,
                    height=colour_result.height,
                    contour_count=sum(layer.rings for layer in colour_result.layers),
                    summary={
                        "total": colour_result.total_shapes,
                        "layers": len(colour_result.layers),
                    },
                    background=colour_result.background,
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
                        )
                        for layer in colour_result.layers
                    ],
                )

            result = reconstruct_base64(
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
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return ReconstructResponse(
            svg=result.svg,
            width=result.width,
            height=result.height,
            contour_count=result.contour_count,
            summary=result.summary,
            shapes=[ReconstructedShape(**shape) for shape in result.shapes],
            mode="mono",
        )
