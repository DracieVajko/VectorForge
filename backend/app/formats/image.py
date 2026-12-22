"""Raster image import and preprocessing (Pillow).

Phase 1 entry point: PNG/JPEG/WEBP come in, are validated against
decompression-bomb limits (docs/14), and are prepared for contour tracing
(grayscale, downscale, contrast normalization).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PIL import Image, ImageOps, UnidentifiedImageError

# Guard against decompression bombs: a crafted image can declare huge
# dimensions while being tiny on disk.
MAX_PIXELS = 64_000_000
SUPPORTED_FORMATS = frozenset({"PNG", "JPEG", "WEBP"})
TRACING_MAX_SIDE = 2048
# Below this size thin strokes are 1-2 px and mask cleanup erases them, so
# the colour pipeline upscales small inputs before tracing.
MIN_TRACE_SIDE = 1024


class ImageError(Exception):
    """The image is unreadable, unsupported or exceeds safety limits."""


@dataclass(frozen=True)
class ImageInfo:
    width: int
    height: int
    mode: str
    format: str
    has_alpha: bool


def load_image(path: str | Path) -> Image.Image:
    """Open and fully decode an image, enforcing the size limit."""
    try:
        image = Image.open(path)
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError(f"cannot read image {str(path)!r}: {exc}") from exc

    if image.format not in SUPPORTED_FORMATS:
        image.close()
        raise ImageError(f"unsupported image format: {image.format!r}")
    if image.width * image.height > MAX_PIXELS:
        image.close()
        raise ImageError(
            f"image too large: {image.width}x{image.height} "
            f"({image.width * image.height} px, limit {MAX_PIXELS})"
        )
    return image


def image_info(path: str | Path) -> ImageInfo:
    with load_image(path) as image:
        has_alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        return ImageInfo(
            width=image.width,
            height=image.height,
            mode=image.mode,
            format=image.format or "",
            has_alpha=has_alpha,
        )


def _flatten_alpha(image: Image.Image) -> Image.Image:
    """Composite transparency onto white; transparent pixels are background."""
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    return image


def dominant_colors(image: Image.Image, count: int = 5) -> list[tuple[str, float]]:
    """Most frequent colors as ``(#rrggbb, share)``, sorted by share."""
    if count < 1:
        raise ImageError("count must be at least 1")
    rgb = _flatten_alpha(image).convert("RGB")
    quantized = rgb.quantize(colors=count, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    total = quantized.width * quantized.height
    if total == 0:
        return []

    results: list[tuple[str, float]] = []
    for index, amount in Counter(quantized.get_flattened_data()).most_common(count):
        offset = cast(int, index) * 3
        r, g, b = palette[offset : offset + 3]
        results.append((f"#{r:02x}{g:02x}{b:02x}", amount / total))
    return results


def preprocess_for_tracing(image: Image.Image, max_side: int = TRACING_MAX_SIDE) -> Image.Image:
    """Grayscale, downscaled, contrast-normalized input for contour tracing."""
    if max_side < 1:
        raise ImageError("max_side must be at least 1")
    processed = _flatten_alpha(image).convert("L")
    longest = max(processed.width, processed.height, 1)
    if longest > max_side:
        scale = max_side / longest
        processed = processed.resize(
            (max(1, round(processed.width * scale)), max(1, round(processed.height * scale))),
            Image.Resampling.LANCZOS,
        )
    return ImageOps.autocontrast(processed)


def preprocess_color(image: Image.Image, max_side: int = TRACING_MAX_SIDE) -> Image.Image:
    """Colour-preserving rescale for the colour-quantizing pipeline.

    ``preprocess_for_tracing`` converts to grayscale, which is right for a
    single binary mask but destroys every colour. Colour tracing needs the RGB
    image at a manageable size, with transparency flattened onto white.

    Small images are upscaled (up to 4x) to ``MIN_TRACE_SIDE``: a 275x182
    scan has one-pixel strokes, and mask cleanup then erases them. Coordinates
    are mapped back to the original space by the caller.
    """
    if max_side < 1:
        raise ImageError("max_side must be at least 1")
    processed = _flatten_alpha(image).convert("RGB")
    longest = max(processed.width, processed.height, 1)
    if longest > max_side:
        scale = max_side / longest
        processed = processed.resize(
            (max(1, round(processed.width * scale)), max(1, round(processed.height * scale))),
            Image.Resampling.LANCZOS,
        )
    elif longest < MIN_TRACE_SIDE:
        # Nearest keeps the exact source colours: LANCZOS invents grey edge
        # shades that quantization then turns into extra layers. Thin strokes
        # still become several pixels wide, which is the point.
        scale = min(4.0, MIN_TRACE_SIDE / longest)
        processed = processed.resize(
            (round(processed.width * scale), round(processed.height * scale)),
            Image.Resampling.NEAREST,
        )
    return processed
