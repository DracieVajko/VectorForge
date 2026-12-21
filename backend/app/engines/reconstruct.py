"""Image -> vector reconstruction service.

Wraps the raster import, contour extraction and native geometry core into one
call used by the HTTP API and the desktop UI.
"""

from __future__ import annotations

import base64
import binascii
import logging
import math
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from app.engines.contour import contours_from_image
from app.engines.regions import filled_svg
from app.engines.vectorize import NativeOptions, VectorizeError, reconstruct_contours
from app.formats.image import ImageError, image_info, load_image
from app.paths import temp_dir as app_temp_dir

if TYPE_CHECKING:  # pragma: no cover
    from app.engines.color_trace import ColorTraceResult

logger = logging.getLogger(__name__)


class ReconstructionError(Exception):
    """The image cannot be reconstructed."""


class SmoothingOptions(TypedDict):
    """Precise types of the tuning values (merge_distance is a whole number)."""

    merge_distance: int
    min_area_ratio: float
    min_color_share: float
    simplify_tolerance: float
    bezier_error: float
    tolerance: float
    corner_threshold: float


def smoothing_options(smoothing: float) -> SmoothingOptions:
    """Map one 0..1 smoothing knob onto the low-level tracing options.

    ``0`` keeps every detail, ``0.5`` reproduces the tuned defaults and ``1``
    merges neighbouring colours, drops more specks, simplifies points harder
    and fits looser Bézier curves. Values outside 0..1 are clamped.
    """
    t = min(1.0, max(0.0, float(smoothing)))
    # Potrace-style alphamax: 20 degrees at 0 (keep every sharp turn), 40
    # degrees at 0.5 (right angles and acute corners stay hard) and 120 at 1
    # (only near reversals split, everything else is smooth).
    angle = 20.0 + 40.0 * t if t <= 0.5 else 40.0 + 160.0 * (t - 0.5)
    return {
        "merge_distance": round(2 + 20 * t),
        "min_area_ratio": 0.00001 * (0.2 + 1.6 * t),
        "min_color_share": 0.002 * (0.5 + t),
        "simplify_tolerance": max(0.0, (t - 0.5) * 4.0),
        "bezier_error": 0.45 + 1.6 * t,
        "tolerance": 0.4 + 0.7 * t,
        "corner_threshold": round(math.cos(math.radians(angle)), 6),
    }


@dataclass(frozen=True)
class ReconstructionOptions:
    threshold: int = 128
    invert: bool | None = None  # None = detect the background automatically
    auto_invert: bool = True
    max_side: int = 2048
    min_area: float = 20.0
    simplify_tolerance: float = 0.0
    tolerance: float = 0.75
    polygon_max_vertices: int = 12
    fit_curves: bool = True
    bezier_error: float = 1.25
    corner_threshold: float = 0.766044
    fill: bool = False
    fill_color: str = "#111111"
    # 0..1 convenience knob; when set it overrides simplify_tolerance,
    # tolerance and bezier_error (see smoothing_options).
    smoothing: float | None = None

    def native_options(self) -> NativeOptions:
        return {
            "tolerance": self.tolerance,
            "polygon_max_vertices": self.polygon_max_vertices,
            "fit_curves": self.fit_curves,
            "bezier_error": self.bezier_error,
            "corner_threshold": self.corner_threshold,
        }


@dataclass(frozen=True)
class ReconstructionResult:
    svg: str
    width: int
    height: int
    contour_count: int
    summary: dict[str, int]
    shapes: list[dict[str, Any]]


def decode_base64_image(payload: str) -> bytes:
    """Decode a data URL or raw base64 string into image bytes."""
    if "," in payload and payload.strip().startswith("data:"):
        payload = payload.split(",", 1)[1]
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ReconstructionError(f"invalid base64 image data: {exc}") from exc


def reconstruct_bytes(
    data: bytes,
    options: ReconstructionOptions | None = None,
) -> ReconstructionResult:
    """Run the full image -> SVG pipeline on raw image bytes."""
    options = options or ReconstructionOptions()
    if options.smoothing is not None:
        tuned = smoothing_options(options.smoothing)
        options = replace(
            options,
            simplify_tolerance=tuned["simplify_tolerance"],
            tolerance=tuned["tolerance"],
            bezier_error=tuned["bezier_error"],
            corner_threshold=tuned["corner_threshold"],
        )
    if not data:
        raise ReconstructionError("empty image payload")

    with tempfile.TemporaryDirectory(dir=str(app_temp_dir())) as tmpdir:
        path = Path(tmpdir) / "input.bin"
        path.write_bytes(data)
        try:
            info = image_info(path)
        except ImageError as exc:
            # Do not leak the server's temporary path into the UI.
            message = str(exc)
            if "cannot read image" in message:
                message = "the uploaded file is not a readable PNG, JPEG or WEBP image"
            raise ReconstructionError(message) from exc

        try:
            contours = contours_from_image(
                path,
                threshold=options.threshold,
                invert=options.invert,
                auto_invert=options.auto_invert,
                max_side=options.max_side,
                min_area=options.min_area,
                simplify_tolerance=options.simplify_tolerance,
            )
        except (ValueError, ImageError) as exc:
            raise ReconstructionError(str(exc)) from exc

        if not contours:
            raise ReconstructionError(
                "no shapes found; try adjusting the threshold or enabling invert "
                "for light content on a dark background"
            )

        try:
            batch = reconstruct_contours(contours, options=options.native_options())
        except VectorizeError as exc:
            raise ReconstructionError(str(exc)) from exc

    body = "\n".join(f"  {result.svg}" for result in batch.results)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{info.width}" height="{info.height}" '
        f'viewBox="0 0 {info.width} {info.height}" fill="none" stroke="#111111" '
        f'stroke-width="1.5">\n{body}\n</svg>\n'
    )

    if options.fill:
        # One compound path with even-odd: inner rings become real holes.
        svg = filled_svg(
            [result.svg for result in batch.results],
            info.width,
            info.height,
            fill=options.fill_color,
        )

    shapes = [
        {"method": result.method, "points": result.points, "svg": result.svg}
        for result in batch.results
    ]
    return ReconstructionResult(
        svg=svg,
        width=info.width,
        height=info.height,
        contour_count=len(contours),
        summary=dict(batch.summary),
        shapes=shapes,
    )


def reconstruct_base64(
    payload: str,
    options: ReconstructionOptions | None = None,
) -> ReconstructionResult:
    """Convenience wrapper for an HTTP body carrying a data URL or base64."""
    return reconstruct_bytes(decode_base64_image(payload), options)


def _text_replacements(
    path: Path, font_family: str | None = None
) -> tuple[list[tuple[int, int, int, int]], str]:
    """Find small ordinary text and turn it into real font elements.

    Returns the boxes to blank before tracing and the SVG ``<text>`` markup
    that replaces them. Custom or large lettering is left to the tracer.
    ``font_family`` is honoured when that family is actually installed;
    otherwise the automatic match is used so the output never claims a font the
    machine does not have.
    """
    from xml.sax.saxutils import escape

    from app.engines.ocr import TesseractOcr, is_plain_text
    from app.engines.typography import (
        FontRegion,
        font_style_attributes,
        resolve_font,
        system_font_paths,
    )

    engine = TesseractOcr()
    if not engine.is_available():
        return [], ""
    regions = engine.recognize(path)
    fonts = system_font_paths()
    if not fonts and not font_family:
        return [], ""
    with load_image(path) as image:
        image_height = image.height
        crops: list = []
        for region in regions:
            left = max(0, region.x)
            top = max(0, region.y)
            right = min(image.width, region.x + region.width)
            bottom = min(image.height, region.y + region.height)
            crops.append(image.crop((left, top, right, bottom)) if right > left and bottom > top else None)
        try:
            from app.engines.curved_text import curved_markup, detect_curved_text

            curved_runs = detect_curved_text(image, engine, fonts, font_family)
        except Exception:
            logger.warning("curved text detection failed", exc_info=True)
            curved_runs = []

    boxes: list[tuple[int, int, int, int]] = [run.box for run in curved_runs]
    markup: list[str] = [curved_markup(run) for run in curved_runs]

    def in_curved_box(region) -> bool:
        centre_x = region.x + region.width / 2
        centre_y = region.y + region.height / 2
        for x, y, width, height in boxes[: len(curved_runs)]:
            if x - 4 <= centre_x <= x + width + 4 and y - 4 <= centre_y <= y + height + 4:
                return True
        return False

    for region, crop in zip(regions, crops, strict=False):
        if not is_plain_text(region, image_height):
            continue
        if in_curved_box(region):
            continue
        observed = FontRegion(
            text=region.text, width=float(region.width), height=float(region.height)
        )
        resolved = resolve_font(fonts, observed, requested=font_family, crop=crop)
        if resolved is None:
            continue
        font_path, family = resolved
        size = max(6.0, region.height * 1.15)
        baseline = region.y + region.height * 0.9
        boxes.append((region.x, region.y, region.width, region.height))
        markup.append(
            f'<text x="{region.x}" y="{baseline:.1f}" '
            f'font-family="{escape(family, {chr(34): "&quot;"})}" '
            f'font-size="{size:.1f}"{font_style_attributes(font_path)} '
            f'fill="#111111">{escape(region.text)}</text>'
        )
    return boxes, "".join(markup)


def reconstruct_color_bytes(
    data: bytes,
    *,
    colors: int = 16,
    max_side: int = 2048,
    min_area_ratio: float = 0.00001,
    simplify_tolerance: float = 0.0,
    merge_distance: int = 12,
    denoise: int = 3,
    tolerance: float = 0.75,
    corner_threshold: float = 0.766044,
    transparent: bool = False,
    gradients: bool = True,
    centerline: bool = False,
    centerline_max_width: float = 0.04,
    smoothing: float | None = None,
    ocr_text: bool = False,
    min_color_share: float = 0.002,
    font_family: str | None = None,
) -> ColorTraceResult:
    """Colour-aware reconstruction from raw bytes."""
    if not data:
        raise ReconstructionError("empty image payload")

    if smoothing is not None:
        tuned = smoothing_options(smoothing)
        merge_distance = tuned["merge_distance"]
        min_area_ratio = tuned["min_area_ratio"]
        simplify_tolerance = tuned["simplify_tolerance"]
        tolerance = tuned["tolerance"]
        corner_threshold = tuned["corner_threshold"]
        min_color_share = tuned["min_color_share"]

    from app.engines.color_trace import ColorTraceError, trace_colors

    with tempfile.TemporaryDirectory(dir=str(app_temp_dir())) as tmpdir:
        path = Path(tmpdir) / "input.bin"
        path.write_bytes(data)
        try:
            image_info(path)
        except ImageError as exc:
            message = str(exc)
            if "cannot read image" in message:
                message = "the uploaded file is not a readable PNG, JPEG or WEBP image"
            raise ReconstructionError(message) from exc
        erase_regions, text_markup = (
            _text_replacements(path, font_family) if ocr_text else ([], "")
        )
        try:
            return trace_colors(
                path,
                colors=colors,
                max_side=max_side,
                min_area_ratio=min_area_ratio,
                simplify_tolerance=simplify_tolerance,
                merge_distance=merge_distance,
                min_color_share=min_color_share,
                denoise=denoise,
                transparent=transparent,
                gradients=gradients,
                centerline=centerline,
                centerline_max_width=centerline_max_width,
                native_options={
                    "tolerance": tolerance,
                    "corner_threshold": corner_threshold,
                    # Colour layers are fragments of one artwork: translating a
                    # fragment opens a crack between fills. Geometry inference
                    # (full circles, clean curves) still runs per contour.
                    "design_passes": False,
                },
                erase_regions=erase_regions,
                text_markup=text_markup,
            )
        except (ColorTraceError, ValueError) as exc:
            raise ReconstructionError(str(exc)) from exc
