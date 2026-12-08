"""Colour-aware reconstruction: quantize, trace per palette entry, fill.

A single binary mask throws away every distinction the artwork had: a logo with
five colours becomes one black outline. This module keeps the colours:

1. reduce the image to a small palette (16 by default, max-coverage quantization
   so rare high-contrast brand colours survive),
2. build one mask per palette entry,
3. trace each mask into rings (dense, unsimplified: primitive fitting needs the
   full contour, and four-corner approximations are ambiguous with circles),
4. reconstruct each ring with the native geometry core,
5. emit one compound, even-odd filled path per colour.

The result is a normal SVG: one shape per colour, absolute path commands, no
transforms, so Illustrator, Affinity, Inkscape and Blender all edit it freely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter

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


def _srgb_to_linear(channel: int) -> float:
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _oklab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Perceptual colour coordinates (Björn Ottosson's OkLab)."""
    r = _srgb_to_linear(rgb[0])
    g = _srgb_to_linear(rgb[1])
    b = _srgb_to_linear(rgb[2])
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _hue_degrees(rgb: tuple[int, int, int]) -> float | None:
    """HSV hue in degrees, or None for near-neutral colours.

    OkLab distance compresses at low lightness, so a dark navy and a dark
    olive measure as close even though they are different hues. Hue decides
    whether those two may merge.
    """
    red, green, blue = (channel / 255.0 for channel in rgb)
    maximum = max(red, green, blue)
    minimum = min(red, green, blue)
    chroma = maximum - minimum
    if chroma < 0.05:
        return None
    if maximum == red:
        hue = ((green - blue) / chroma) % 6.0
    elif maximum == green:
        hue = (blue - red) / chroma + 2.0
    else:
        hue = (red - green) / chroma + 4.0
    return hue * 60.0


def _hue_distance(a: float | None, b: float | None) -> float:
    """Circular hue distance; neutral colours are compatible with anything."""
    if a is None or b is None:
        return 0.0
    difference = abs(a - b) % 360.0
    return min(difference, 360.0 - difference)


def _merge_similar_colors(
    quantized: Image.Image,
    palette: list[tuple[int, int, int]],
    *,
    threshold: float = 0.09,
    max_hue_distance: float = 30.0,
) -> tuple[Image.Image, dict[int, int]]:
    """Merge palette entries that are perceptually the same colour.

    Max-coverage quantization splits a flat region into two near-identical
    shades at JPEG gradients (`#089a31` / `#12b430`, OkLab distance 0.078).
    Tracing the second shade produces thin bands that bulge outside the
    parent shape. Entries closer than ``threshold`` collapse into the larger
    one; genuinely different brand colours stay apart. The hue guard keeps
    dark navy and dark olive separate: OkLab rates them close, the eye does
    not.
    """
    data = quantized.tobytes()
    counts: dict[int, int] = {}
    for value in data:
        counts[value] = counts.get(value, 0) + 1
    labs = {index: _oklab(palette[index]) for index in counts}
    hues = {index: _hue_degrees(palette[index]) for index in counts}
    order = sorted(counts, key=lambda index: -counts[index])

    mapping: dict[int, int] = {}
    representatives: list[int] = []
    for index in order:
        lab = labs[index]
        for representative in representatives:
            other = labs[representative]
            distance = sum((lab[c] - other[c]) ** 2 for c in range(3)) ** 0.5
            if distance <= threshold and _hue_distance(
                hues[index], hues[representative]
            ) <= max_hue_distance:
                mapping[index] = representative
                break
        else:
            mapping[index] = index
            representatives.append(index)

    remapped = bytes(mapping[value] for value in data)
    merged = Image.frombytes("P", quantized.size, remapped)
    merged.putpalette(quantized.getpalette() or [])
    new_counts: dict[int, int] = {}
    for value in remapped:
        new_counts[value] = new_counts.get(value, 0) + 1
    return merged, new_counts


def _merge_rare_colors(
    quantized: Image.Image,
    palette: list[tuple[int, int, int]],
    *,
    min_share: float = 0.002,
) -> tuple[Image.Image, dict[int, int]]:
    """Fold anti-aliasing shades into the real colour they belong to.

    Max-coverage quantization keeps rare brand colours, but it also gives
    every anti-aliased fringe its own palette entry. Those fringes are thin
    outlines with no interior: traced as layers they cut glyphs into strips
    and paint halos over text. A colour needs at least ``min_share`` of the
    image to survive on its own; rarer entries are reassigned to the nearest
    surviving colour in OkLab.
    """
    data = quantized.tobytes()
    counts: dict[int, int] = {}
    for value in data:
        counts[value] = counts.get(value, 0) + 1
    total = len(data)
    if total == 0:
        return quantized, counts

    large = [index for index, count in counts.items() if count / total >= min_share]
    if not large:
        return quantized, counts
    labs = {index: _oklab(palette[index]) for index in counts}
    hues = {index: _hue_degrees(palette[index]) for index in counts}
    labels = {index: _oklab(palette[index]) for index in large}

    mapping: dict[int, int] = {}
    for index in counts:
        if index in large:
            mapping[index] = index
            continue
        lab = labs[index]
        hue = hues[index]
        # Hue-compatible survivors first: OkLab alone would fold a rare navy
        # border into a dark olive background.
        compatible = [
            candidate
            for candidate in large
            if _hue_distance(hue, hues[candidate]) <= 30.0
        ]
        candidates = compatible or large
        mapping[index] = min(
            candidates,
            key=lambda candidate: sum(
                (lab[channel] - labels[candidate][channel]) ** 2 for channel in range(3)
            ),
        )

    remapped = bytes(mapping[value] for value in data)
    merged = Image.frombytes("P", quantized.size, remapped)
    merged.putpalette(quantized.getpalette() or [])
    new_counts: dict[int, int] = {}
    for value in remapped:
        new_counts[value] = new_counts.get(value, 0) + 1
    return merged, new_counts


def _clean_mask(
    flat: bytearray,
    width: int,
    height: int,
    bbox: tuple[int, int, int, int],
) -> bytearray:
    """Drop one-pixel lines and specks from a colour mask.

    Anti-aliased fringes and JPEG seams are one pixel wide. Left in, they trace
    as long slivers and paint spikes across lettering. A rank filter keeps a
    foreground pixel only when its 3x3 neighbourhood has at least four
    foreground pixels, so a one-pixel line disappears while a two-pixel glyph
    stroke survives (the median filter cannot make that distinction).
    """
    x0, y0, x1, y1 = bbox
    # Pad by one pixel so the filter sees background around the region's edge;
    # without the padding a one-pixel line is clamped against itself and
    # survives its own cleanup.
    pad_x0 = max(0, x0 - 1)
    pad_y0 = max(0, y0 - 1)
    pad_x1 = min(width - 1, x1 + 1)
    pad_y1 = min(height - 1, y1 + 1)
    crop_width = pad_x1 - pad_x0 + 1
    crop_height = pad_y1 - pad_y0 + 1
    if crop_width <= 0 or crop_height <= 0:
        return flat
    crop = bytearray(crop_width * crop_height)
    for row, y in enumerate(range(pad_y0, pad_y1 + 1)):
        crop[row * crop_width : (row + 1) * crop_width] = flat[
            y * width + pad_x0 : y * width + pad_x1 + 1
        ]
    image = Image.frombytes("L", (crop_width, crop_height), bytes(crop)).point(
        lambda value: 255 if value else 0
    )
    raw = image.filter(ImageFilter.RankFilter(3, 5)).tobytes()
    cleaned = bytearray(flat)
    for y in range(y0, y1 + 1):
        source = (y - pad_y0) * crop_width + (x0 - pad_x0)
        target = y * width + x0
        for column in range(x1 - x0 + 1):
            cleaned[target + column] = 1 if raw[source + column] else 0
    return cleaned


def _ring_bbox(ring: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [point[0] for point in ring]
    ys = [point[1] for point in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _is_sliver(ring: list[tuple[float, float]]) -> bool:
    """A long one-to-two-pixel line: JPEG seam or anti-aliasing fringe.

    These trace as filled needles that cut across lettering. Text strokes are
    thicker relative to their length, so they stay.
    """
    min_x, min_y, max_x, max_y = _ring_bbox(ring)
    longest = max(max_x - min_x, max_y - min_y)
    shortest = min(max_x - min_x, max_y - min_y)
    return longest > 30.0 and shortest / max(longest, 1e-9) < 0.035


def _contains(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float]) -> bool:
    return (
        outer[0] <= inner[0] + 1e-9
        and outer[1] <= inner[1] + 1e-9
        and outer[2] >= inner[2] - 1e-9
        and outer[3] >= inner[3] - 1e-9
    )


def _border_colour(image: Image.Image) -> tuple[int, int, int] | None:
    """Most common exact colour along the image border.

    The palette can miss the background entirely: max-coverage quantization
    may choose one dark entry for both a navy background and olive artwork,
    and the rect then paints the wrong colour. The border itself is the
    authority.
    """
    width, height = image.size
    if width == 0 or height == 0:
        return None
    pixels = image.convert("RGB")
    counts: dict[tuple[int, int, int], int] = {}
    for x in range(width):
        for point in ((x, 0), (x, height - 1)):
            colour = pixels.getpixel(point)
            counts[colour] = counts.get(colour, 0) + 1
    for y in range(height):
        for point in ((0, y), (width - 1, y)):
            colour = pixels.getpixel(point)
            counts[colour] = counts.get(colour, 0) + 1
    return max(counts, key=counts.get) if counts else None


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
    max_side: int = 2048,
    min_area: float = 0.0,
    min_area_ratio: float = 0.00005,
    simplify_tolerance: float = 0.0,
    denoise: int = 3,
    merge_distance: int = 12,
    min_color_share: float = 0.002,
    background: str | None = None,
    quantize_method: str = "maxcoverage",
    clean_masks: bool = True,
    native_options: dict | None = None,
) -> ColorTraceResult:
    """Reconstruct a raster image as colour-filled vector layers.

    The dominant border colour is emitted as a plain ``<rect>`` instead of a
    traced path: tracing the background wastes most of the geometry budget on
    a shape that is just the canvas.
    """
    if colors < 2 or colors > 64:
        raise ColorTraceError("colors must be between 2 and 64")
    methods = {
        "mediancut": Image.Quantize.MEDIANCUT,
        "maxcoverage": Image.Quantize.MAXCOVERAGE,
        "fastoctree": Image.Quantize.FASTOCTREE,
    }
    quantize = methods.get(quantize_method.lower())
    if quantize is None:
        raise ColorTraceError(f"unknown quantize method {quantize_method!r}")

    with load_image(path) as image:
        original_width, original_height = image.size
        processed = preprocess_color(image, max_side=max_side)

    if denoise >= 3:
        # JPEG and AI-generated images are full of single-pixel noise; without
        # this every speckle becomes its own ring.
        processed = processed.filter(ImageFilter.MedianFilter(size=denoise))

    # MAXCOVERAGE keeps rare high-contrast colours (white wordmarks, brand
    # accents). MEDIANCUT spends the palette on the dominant background and
    # averaged white text into the surrounding glow (measured: #fbfcfc -> #6c8284).
    quantized = processed.quantize(colors=colors, method=quantize)
    quantized, palette, _merged_counts = _merge_palette(quantized, merge_distance)
    quantized, _similar_counts = _merge_similar_colors(quantized, palette)
    quantized, counts = _merge_rare_colors(
        quantized, palette, min_share=min_color_share
    )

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
    if background_hex is None:
        border = _border_colour(processed)
        if border is not None:
            background_hex = _hex(border)
        elif background_index is not None:
            rgb = (
                palette[background_index]
                if background_index < len(palette)
                else (255, 255, 255)
            )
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
        flat = _clean_mask(flat, width, height, box) if clean_masks else flat
        box = _bbox(flat, width, height)
        if box is None:
            continue
        rings = stitch(segments_flat(flat, width, height, box))
        areas = [_ring_area(ring) * scale_x * scale_y for ring in rings]
        large = [i for i, area in enumerate(areas) if area >= area_floor]
        large_boxes = [_ring_bbox(rings[i]) for i in large]
        kept = 0
        for position, ring in enumerate(rings):
            if _is_sliver(ring):
                continue
            if areas[position] < area_floor:
                # A small ring enclosed by a kept ring is a counter (`O`, `A`,
                # `e`), not a speck. Dropping it fills the letter.
                bbox = _ring_bbox(ring)
                if not any(_contains(large_box, bbox) for large_box in large_boxes):
                    continue
            simplified = _simplify(ring, simplify_tolerance)
            if len(simplified) < 3:
                continue
            requests.append([[x * scale_x, y * scale_y] for x, y in simplified])
            owners.append((index, areas[position]))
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
