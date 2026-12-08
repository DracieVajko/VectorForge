"""Colour-aware reconstruction: quantize, trace per palette entry, fill.

A single binary mask throws away every distinction the artwork had: a logo with
five colours becomes one black outline. This module keeps the colours:

1. reduce the image to a small palette (16 by default, median cut),
2. build one mask per palette entry,
3. trace each mask into rings,
4. reconstruct each ring with the native geometry core,
5. emit one compound, even-odd filled path per colour.

The result is a normal SVG: one shape per colour, absolute path commands, no
transforms, so Illustrator, Affinity, Inkscape and Blender all edit it freely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from app.engines.masktrace import segments_flat, stitch
from app.engines.regions import shape_to_path
from app.engines.vectorize import VectorizeError, reconstruct_contours
from app.formats.image import load_image, preprocess_color


class ColorTraceError(Exception):
    pass


@dataclass
class ColorLayer:
    color: str
    pixels: int
    rings: int
    shapes: int
    path_data: str = ""


@dataclass
class ColorTraceResult:
    svg: str
    width: int
    height: int
    layers: list[ColorLayer] = field(default_factory=list)
    total_shapes: int = 0


def _hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _bbox(flat: bytearray, width: int, height: int) -> tuple[int, int, int, int] | None:
    """Inclusive bounding box of foreground pixels, or None when empty."""
    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        row = y * width
        for x in range(width):
            if flat[row + x]:
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)
    if max_x < 0:
        return None
    return (min_x, min_y, max_x, max_y)


def _ring_area(ring: list[tuple[float, float]]) -> float:
    total = 0.0
    for index in range(len(ring)):
        x1, y1 = ring[index]
        x2, y2 = ring[(index + 1) % len(ring)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _simplify(ring: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    from app.engines.contour import simplify_contour

    return simplify_contour(ring, tolerance) if tolerance > 0 else ring


def _merge_palette(
    quantized: Image.Image, distance: int = 28
) -> tuple[Image.Image, list[tuple[int, int, int]], dict[int, int]]:
    """Collapse palette entries that are visually the same colour.

    Median cut happily produces #101010, #111111 and #121212 for one dark
    background, which triples the layer count for no visual gain.
    """
    palette = quantized.getpalette() or []
    counts: dict[int, int] = {}
    for value in quantized.tobytes():
        counts[value] = counts.get(value, 0) + 1

    # Order by pixel count so the dominant entries survive merging.
    order = sorted(counts, key=lambda index: -counts[index])
    representatives: list[tuple[int, int, int]] = []
    mapping: dict[int, int] = {}

    for index in order:
        rgb = tuple(palette[index * 3 : index * 3 + 3])  # type: ignore[assignment]
        if len(rgb) != 3:
            rgb = (0, 0, 0)
        for position, existing in enumerate(representatives):
            if max(abs(rgb[i] - existing[i]) for i in range(3)) <= distance:
                mapping[index] = position
                break
        else:
            mapping[index] = len(representatives)
            representatives.append(rgb)  # type: ignore[arg-type]

    # Remap the indexed image.
    data = quantized.tobytes()
    remapped = bytes(mapping.get(value, 0) for value in data)
    merged = Image.frombytes("P", quantized.size, remapped)
    flat_palette: list[int] = []
    for rgb in representatives:
        flat_palette.extend(rgb)
    merged.putpalette(flat_palette + [0] * (768 - len(flat_palette)))
    return merged, representatives, counts


def _border_index(quantized: Image.Image, width: int, height: int) -> int | None:
    """Most common palette index along the image border (the background)."""
    data = quantized.tobytes()
    counts: dict[int, int] = {}
    for x in range(width):
        for y in (0, height - 1):
            value = data[y * width + x]
            counts[value] = counts.get(value, 0) + 1
    for y in range(height):
        for x in (0, width - 1):
            value = data[y * width + x]
            counts[value] = counts.get(value, 0) + 1
    if not counts:
        return None
    return max(counts, key=lambda index: counts[index])


def trace_colors(
    path: str | Path,
    *,
    colors: int = 16,
    max_side: int = 768,
    min_area: float = 0.0,
    min_area_ratio: float = 0.00015,
    simplify_tolerance: float = 0.4,
    denoise: int = 3,
    merge_distance: int = 16,
    background: str | None = None,
    native_options: dict | None = None,
) -> ColorTraceResult:
    """Reconstruct a raster image as colour-filled vector layers.

    The dominant border colour is emitted as a plain ``<rect>`` instead of a
    traced path: tracing the background wastes most of the geometry budget on
    a shape that is just the canvas.
    """
    if colors < 2 or colors > 64:
        raise ColorTraceError("colors must be between 2 and 64")

    with load_image(path) as image:
        original_width, original_height = image.size
        processed = preprocess_color(image, max_side=max_side)

    if denoise >= 3:
        from PIL import ImageFilter

        # JPEG and AI-generated images are full of single-pixel noise; without
        # this every speckle becomes its own ring.
        processed = processed.filter(ImageFilter.MedianFilter(size=denoise))

    quantized = processed.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    quantized, palette, _merged_counts = _merge_palette(quantized, merge_distance)
    counts: dict[int, int] = {}
    for value in quantized.tobytes():
        counts[value] = counts.get(value, 0) + 1

    width, height = quantized.size
    scale_x = original_width / width
    scale_y = original_height / height
    area_floor = max(min_area, min_area_ratio * original_width * original_height)

    if len(counts) < 2:
        raise ColorTraceError(
            "the image is a single flat colour, so there is no artwork to trace"
        )

    background_index = _border_index(quantized, width, height)
    background_hex = background
    if background_hex is None and background_index is not None:
        rgb = palette[background_index] if background_index < len(palette) else (255, 255, 255)
        background_hex = _hex((rgb[0], rgb[1], rgb[2]))
    background_hex = background_hex or "#ffffff"

    # Background first: the most common colour at the border of the image.
    order = sorted(counts, key=lambda index: -counts[index])

    requests: list[list[list[float]]] = []
    owners: list[tuple[int, float]] = []
    per_layer: dict[int, int] = {}

    for index in order:
        if index == background_index:
            continue  # painted as a plain rect below
        row_data = quantized.tobytes()
        flat = bytearray(1 if value == index else 0 for value in row_data)
        box = _bbox(flat, width, height)
        if box is None:
            continue
        rings = stitch(segments_flat(flat, width, height, box))
        kept = 0
        for ring in rings:
            if _ring_area(ring) * scale_x * scale_y < area_floor:
                continue
            simplified = _simplify(ring, simplify_tolerance)
            if len(simplified) < 3:
                continue
            requests.append([[x * scale_x, y * scale_y] for x, y in simplified])
            owners.append((index, _ring_area(ring)))
            kept += 1
        per_layer[index] = kept

    if not requests:
        raise ColorTraceError(
            "no shapes found; try lowering min_area or raising the colour count"
        )

    try:
        batch = reconstruct_contours(requests, options=native_options or {})
    except VectorizeError as exc:
        raise ColorTraceError(str(exc)) from exc

    # Group reconstructed shapes by colour, keeping the painted order.
    groups: dict[int, list[str]] = {}
    for (index, _area), result in zip(owners, batch.results, strict=False):
        groups.setdefault(index, []).append(result.svg)

    parts: list[str] = []
    layers: list[ColorLayer] = []
    total_shapes = 0
    for index in order:
        if index == background_index:
            continue
        shapes = groups.get(index)
        if not shapes:
            continue
        data_parts = [d for d in (shape_to_path(s) for s in shapes) if d]
        if not data_parts:
            continue
        rgb = palette[index] if index < len(palette) else (0, 0, 0)
        colour = _hex((rgb[0], rgb[1], rgb[2]))
        merged = " ".join(data_parts)
        parts.append(f'<path d="{merged}" fill="{colour}" fill-rule="evenodd" />')
        layers.append(
            ColorLayer(color=colour, pixels=counts[index], rings=per_layer.get(index, 0), shapes=len(shapes), path_data=merged)
        )
        total_shapes += len(shapes)

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{original_width}" '
        f'height="{original_height}" viewBox="0 0 {original_width} {original_height}">'
        f'<rect width="{original_width}" height="{original_height}" fill="{background_hex}" />'
        + "".join(parts)
        + "</svg>"
    )
    return ColorTraceResult(
        svg=svg,
        width=original_width,
        height=original_height,
        layers=layers,
        total_shapes=total_shapes,
    )
