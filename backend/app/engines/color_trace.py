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

import math
import xml.etree.ElementTree as ET
from array import array
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import cast

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException
from PIL import Image, ImageChops, ImageFilter, ImageStat

from app.benchmark.metrics import boundary_pixels, kasa_circle
from app.engines.layer_stack import (
    extend_under,
    give_owners,
    soft_edges,
    split_flat_shades,
)
from app.engines.masktrace import segments_flat, stitch
from app.engines.regions import IDENTITY, shape_to_path
from app.engines.vectorize import NativeOptions, VectorizeError, reconstruct_contours
from app.formats.image import load_image, preprocess_color
from app.formats.paths import circle_to_path


class ColorTraceError(Exception):
    pass


@dataclass
class ColorLayer:
    color: str
    pixels: int
    rings: int
    shapes: int
    path_data: str = ""
    fill: str = ""
    defs: str = ""
    element: str = ""


@dataclass
class ColorTraceResult:
    svg: str
    width: int
    height: int
    layers: list[ColorLayer] = field(default_factory=list)
    total_shapes: int = 0
    background: str = ""
    # Real ``<text>`` elements that replaced erased lettering.
    text_markup: str = ""


@dataclass(frozen=True)
class ColorTraceOptions:
    """Every knob of the colour tracing pipeline, validated up front."""

    colors: int = 16
    max_side: int = 2048
    min_area: float = 0.0
    min_area_ratio: float = 0.00001
    simplify_tolerance: float = 0.0
    denoise: int = 3
    merge_distance: int = 12
    min_color_share: float = 0.002
    background: str | None = None
    transparent: bool = False
    gradients: bool = True
    centerline: bool = False
    centerline_max_width: float = 0.04
    quantize_method: str = "maxcoverage"
    clean_masks: bool = True
    native_options: NativeOptions | None = None
    erase_regions: Sequence[tuple[int, int, int, int]] = ()
    text_markup: str = ""

    def __post_init__(self) -> None:
        if self.colors != 0 and not 2 <= self.colors <= 64:
            raise ColorTraceError("colors must be 0 (auto) or between 2 and 64")
        if not 0 < self.centerline_max_width <= 0.5:
            raise ColorTraceError("centerline_max_width must be in (0, 0.5]")


def _is_line_art(quantized: Image.Image) -> bool:
    """True for dark ink on light paper: two neutral colours, light dominant.

    Such an image sits almost entirely on a paper colour and an ink colour.
    A 16-entry palette spends too many entries on anti-aliasing greys and the
    traced ink boundary gets chunky; a finer palette before the merge steps
    fixes it without adding output layers.

    The light-dominant test matters: a dark logo background with white text
    also has two dominant colours, but re-quantizing it splits the smooth dark
    gradient into speckles.
    """
    colours = quantized.getcolors() or []
    if len(colours) < 2:
        return False
    total = quantized.width * quantized.height
    top = sorted(colours, reverse=True)[:2]
    if sum(count for count, _ in top) < 0.98 * total:
        return False
    palette = quantized.getpalette() or []
    luminances: list[float] = []
    for _count, index in top:
        offset = cast(int, index) * 3
        red, green, blue = palette[offset : offset + 3]
        if max(red, green, blue) - min(red, green, blue) > 20:
            return False  # coloured artwork, not ink on paper
        luminances.append(0.2126 * red + 0.7152 * green + 0.0722 * blue)
    paper, ink = luminances
    return paper >= 190.0 and ink <= 90.0


def _hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _bbox(flat: bytearray, width: int, height: int) -> tuple[int, int, int, int] | None:
    """Inclusive bounding box of foreground pixels, or None when empty.

    Row-wise ``find``/``rfind`` run in C; scanning every pixel in Python made
    this the most expensive helper on a 2048x2048 layer set.
    """
    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        row = y * width
        start = flat.find(b"\x01", row, row + width)
        if start < 0:
            continue
        end = flat.rfind(b"\x01", row, row + width)
        x1, x2 = start - row, end - row
        min_x = min(min_x, x1)
        max_x = max(max_x, x2)
        min_y = min(min_y, y)
        max_y = y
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


def _ring_requests(
    rings: list[list[tuple[float, float]]],
    scale_x: float,
    scale_y: float,
    area_floor: float,
    simplify_tolerance: float,
) -> list[tuple[list[list[float]], float]]:
    """Keep, simplify and scale rings; returns (request, area) per kept ring.

    Sliver, speck, containment and area filters are shared by the gradient
    branch, the per-layer branch and the centerline fallback.
    """
    areas = [_ring_area(ring) * scale_x * scale_y for ring in rings]
    large = [index for index, area in enumerate(areas) if area >= area_floor]
    large_boxes = [_ring_bbox(rings[index]) for index in large]
    kept: list[tuple[list[list[float]], float]] = []
    for position, ring in enumerate(rings):
        if not _keep_ring(ring, areas[position], area_floor, large_boxes):
            continue
        simplified = _simplify(ring, simplify_tolerance)
        if len(simplified) < 3:
            continue
        kept.append(
            ([[x * scale_x, y * scale_y] for x, y in simplified], areas[position])
        )
    return kept


def _rebuild_indexed(
    quantized: Image.Image,
    mapping: dict[int, int],
    palette: list[int] | None = None,
) -> tuple[Image.Image, dict[int, int]]:
    """Remap palette indices, rebuild the P image and recount."""
    remapped = bytes(mapping[value] for value in quantized.tobytes())
    merged = Image.frombytes("P", quantized.size, remapped)
    merged.putpalette(palette if palette is not None else (quantized.getpalette() or []))
    counts: dict[int, int] = {}
    for value in remapped:
        counts[value] = counts.get(value, 0) + 1
    return merged, counts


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
        rgb = tuple(palette[int(index) * 3 : int(index) * 3 + 3])
        if len(rgb) != 3:
            rgb = (0, 0, 0)
        for position, existing in enumerate(representatives):
            if max(abs(rgb[i] - existing[i]) for i in range(3)) <= distance:
                mapping[index] = position
                break
        else:
            mapping[index] = len(representatives)
            representatives.append(rgb)

    # Remap the indexed image.
    flat_palette: list[int] = []
    for rgb in representatives:
        flat_palette.extend(rgb)
    merged, _new_counts = _rebuild_indexed(
        quantized, mapping, flat_palette + [0] * (768 - len(flat_palette))
    )
    return merged, representatives, counts


def _srgb_to_linear(channel: int) -> float:
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _oklab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Perceptual colour coordinates (BjÃ¶rn Ottosson's OkLab)."""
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

    return _rebuild_indexed(quantized, mapping)


def _merge_rare_colors(
    quantized: Image.Image,
    palette: list[tuple[int, int, int]],
    *,
    min_share: float = 0.002,
    max_merge_distance: float = 0.15,
) -> tuple[Image.Image, dict[int, int]]:
    """Fold anti-aliasing shades into the real colour they belong to.

    Max-coverage quantization keeps rare brand colours, but it also gives
    every anti-aliased fringe its own palette entry. Those fringes are thin
    outlines with no interior: traced as layers they cut glyphs into strips
    and paint halos over text. A colour needs at least ``min_share`` of the
    image to survive on its own; rarer entries are reassigned to the nearest
    surviving colour in OkLab, but only when that colour is perceptually
    close (``max_merge_distance``). A rare white line on a dark plate is a
    detail, not a fringe, and keeps its own layer.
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
        nearest = min(
            candidates,
            key=lambda candidate: sum(
                (lab[channel] - labels[candidate][channel]) ** 2 for channel in range(3)
            ),
        )
        distance = sum(
            (lab[channel] - labels[nearest][channel]) ** 2 for channel in range(3)
        ) ** 0.5
        # A fringe sits almost on top of its parent colour. Anything farther
        # is a real detail (white line on a dark plate) and keeps its layer.
        mapping[index] = nearest if distance <= max_merge_distance else index

    return _rebuild_indexed(quantized, mapping)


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


def _keep_ring(
    ring: list[tuple[float, float]],
    area: float,
    area_floor: float,
    large_boxes: list[tuple[float, float, float, float]],
) -> bool:
    """Sliver and speck filter shared by the gradient and layer branches."""
    if _is_sliver(ring):
        return False
    if area < area_floor:
        # A small ring enclosed by a kept ring is a counter (`O`, `A`, `e`),
        # not a speck. Dropping it fills the letter.
        bbox = _ring_bbox(ring)
        return any(_contains(box, bbox) for box in large_boxes)
    return True


def _border_color(image: Image.Image) -> tuple[int, int, int] | None:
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
            colour = cast(tuple[int, int, int], pixels.getpixel(point))
            counts[colour] = counts.get(colour, 0) + 1
    for y in range(height):
        for point in ((0, y), (width - 1, y)):
            colour = cast(tuple[int, int, int], pixels.getpixel(point))
            counts[colour] = counts.get(colour, 0) + 1
    return max(counts, key=lambda value: counts[value]) if counts else None


def _background_indices(
    quantized: Image.Image,
    palette: list[tuple[int, int, int]],
    width: int,
    height: int,
    *,
    smooth: float = 0.06,
    distinct: frozenset[int] = frozenset(),
) -> set[int]:
    """Palette entries that make up the background.

    The graph is built between palette entries that touch in the image and are
    perceptually adjacent (a gradient step is tiny; a logo edge is not). A
    breadth-first walk starts at every border colour, so a smooth gradient
    background is absorbed as one region while the artwork stays separate.
    This is what makes a transparent cutout possible. ``distinct`` entries are
    flat areas that must not be joined with each other.
    """
    data = quantized.tobytes()
    present = set(data)
    labs = {index: _oklab(palette[index]) for index in present if index < len(palette)}
    adjacency: dict[int, set[int]] = {index: set() for index in present}

    def link(a: int, b: int) -> None:
        if a == b or a not in labs or b not in labs:
            return
        if a in distinct and b in distinct:
            return  # two flat areas, not two steps of a gradient
        lab_a, lab_b = labs[a], labs[b]
        distance = sum((lab_a[channel] - lab_b[channel]) ** 2 for channel in range(3)) ** 0.5
        if distance <= smooth:
            adjacency[a].add(b)
            adjacency[b].add(a)

    step = 1 if width * height <= 1_500_000 else 2
    for y in range(0, height, step):
        row = y * width
        for x in range(0, width - step, step):
            link(data[row + x], data[row + x + step])
        if y + step < height:
            next_row = (y + step) * width
            for x in range(0, width, step):
                link(data[row + x], data[next_row + x])

    background: set[int] = set()
    stack: list[int] = []
    for x in range(width):
        for value in (data[x], data[(height - 1) * width + x]):
            if value not in background:
                background.add(value)
                stack.append(value)
    for y in range(height):
        for value in (data[y * width], data[y * width + width - 1]):
            if value not in background:
                background.add(value)
                stack.append(value)
    while stack:
        current = stack.pop()
        for neighbour in adjacency.get(current, ()):
            if neighbour not in background:
                background.add(neighbour)
                stack.append(neighbour)
    return background


def _background_mask(
    data: bytes,
    palette: list[tuple[int, int, int]],
    width: int,
    height: int,
    *,
    smooth: float = 0.06,
    candidates: set[int] | None = None,
) -> bytearray:
    """Pixels connected to the border through perceptually smooth steps.

    The palette walk in :func:`_background_indices` works on colour entries, so
    a background colour that also appears inside the artwork (a navy shadow
    between two bird shapes) is treated as background everywhere and leaves a
    hole. This mask grows from the border pixel by pixel and cannot cross a
    sharp edge, so enclosed patches of the same colour stay foreground.

    Scanline flood fill: each iteration marks a whole horizontal span, which
    keeps a 2048x2048 background fast in pure Python.
    """
    if width <= 0 or height <= 0:
        return bytearray()
    labs = {index: _oklab(palette[index]) for index in set(data) if index < len(palette)}
    limit = smooth * smooth
    visited = bytearray(width * height)

    # Palette entries are bytes, so the whole near() test is two table
    # lookups. A dict lookup plus three subtractions per pixel made this the
    # second most expensive stage on 2048x2048 images.
    closeness = bytearray(256 * 256)
    present = list(labs)
    for first in present:
        a = labs[first]
        for second in present:
            b = labs[second]
            if (
                (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
                <= limit
            ):
                closeness[first * 256 + second] = 1

    allowed = bytearray(256)
    if candidates is None:
        for index in present:
            allowed[index] = 1
    else:
        for index in candidates:
            if 0 <= index < 256:
                allowed[index] = 1

    def near(position: int, reference: int) -> bool:
        value = data[position]
        return bool(allowed[value]) and bool(closeness[value * 256 + reference])

    stack: list[tuple[int, int]] = []
    for x in range(width):
        stack.append((x, 0))
        stack.append((x, height - 1))
    for y in range(height):
        stack.append((0, y))
        stack.append((width - 1, y))

    while stack:
        x, y = stack.pop()
        row = y * width
        if visited[row + x]:
            continue
        reference = data[row + x]
        x1 = x
        while x1 > 0 and not visited[row + x1 - 1] and near(row + x1 - 1, reference):
            x1 -= 1
        x2 = x
        while x2 + 1 < width and not visited[row + x2 + 1] and near(row + x2 + 1, reference):
            x2 += 1
        for xx in range(x1, x2 + 1):
            visited[row + xx] = 1

        for ny in (y - 1, y + 1):
            if ny < 0 or ny >= height:
                continue
            next_row = ny * width
            xx = x1
            while xx <= x2:
                while xx <= x2 and (
                    visited[next_row + xx] or not near(next_row + xx, reference)
                ):
                    xx += 1
                if xx > x2:
                    break
                stack.append((xx, ny))
                while (
                    xx <= x2
                    and not visited[next_row + xx]
                    and near(next_row + xx, reference)
                ):
                    xx += 1
    return visited


def _gradient_score(
    samples: list[tuple[float, float, int, int, int]],
    projections: list[float],
    variance: float,
) -> float:
    """Residual of a linear colour-vs-projection fit, normalised by variance."""
    total = 0.0
    count = len(samples)
    mean_t = sum(projections) / count
    for channel in (2, 3, 4):
        values = [sample[channel] for sample in samples]
        mean_c = sum(values) / count
        covariance = sum(
            (t - mean_t) * (c - mean_c)
            for t, c in zip(projections, values, strict=True)
        )
        slope_var = sum((t - mean_t) ** 2 for t in projections)
        slope = covariance / slope_var if slope_var > 1e-9 else 0.0
        intercept = mean_c - slope * mean_t
        total += sum(
            (c - (intercept + slope * t)) ** 2
            for t, c in zip(projections, values, strict=True)
        )
    return total / max(variance, 1e-9)


def _ramp_is_monotonic(colours: Sequence[tuple[float, float, float]]) -> bool:
    """True when luminance only rises or only falls along the ramp.

    A radial vignette is monotonic. A fit that darkens and then lightens again
    is not a glow: the bins are mixing rings, and painting that ramp makes the
    background visibly wrong. Reject it and use the flat/linear fallback.
    """
    luminance = [
        0.2126 * colour[0] + 0.7152 * colour[1] + 0.0722 * colour[2]
        for colour in colours
    ]
    direction = 0
    for previous, current in pairwise(luminance):
        delta = current - previous
        if abs(delta) < 4.0:
            continue
        sign = 1 if delta > 0 else -1
        if direction and sign != direction:
            return False
        direction = sign
    return True


# Four directions tried by every linear/radial background fit.
_GRADIENT_DIRECTIONS: tuple[
    tuple[tuple[float, float], tuple[float, float, float, float]], ...
] = (
    ((1.0, 0.0), (0.0, 0.0, 1.0, 0.0)),
    ((0.0, 1.0), (0.0, 0.0, 0.0, 1.0)),
    ((0.70710678, 0.70710678), (0.0, 0.0, 1.0, 1.0)),
    ((0.70710678, -0.70710678), (0.0, 1.0, 1.0, 0.0)),
)


def _sample_stats(
    samples: Sequence[tuple[float, float, int, int, int]],
) -> tuple[list[float], float]:
    """Per-channel mean RGB and total squared deviation of sampled pixels."""
    mean_rgb = [
        sum(sample[channel] for sample in samples) / len(samples) for channel in (2, 3, 4)
    ]
    variance = sum(
        (sample[channel] - mean_rgb[channel - 2]) ** 2
        for sample in samples
        for channel in (2, 3, 4)
    )
    return mean_rgb, variance


def _bin_ramp(
    samples: Sequence[tuple[float, float, int, int, int]],
    projections: Sequence[float],
    bins: int,
    low: float,
    high: float,
    mean_rgb: Sequence[float],
) -> list[tuple[float, float, float]]:
    """Average each projection bin, carrying the previous colour forward."""
    span = max(high - low, 1e-9)
    buckets: list[list[tuple[int, int, int]]] = [[] for _ in range(bins)]
    for sample, projection in zip(samples, projections, strict=True):
        position = min(bins - 1, int((projection - low) / span * bins))
        buckets[position].append((sample[2], sample[3], sample[4]))
    ramp: list[tuple[float, float, float]] = []
    last = [float(value) for value in mean_rgb]
    for bucket in buckets:
        if bucket:
            last = [sum(colour[channel] for colour in bucket) / len(bucket) for channel in range(3)]
        ramp.append((float(last[0]), float(last[1]), float(last[2])))
    return ramp


def _render_stops(ramp: Sequence[tuple[float, float, float]], bins: int) -> str:
    """Format a binned colour ramp as SVG gradient stops."""
    return "".join(
        f'<stop offset="{position / (bins - 1):g}" '
        f'stop-color="rgb({round(colour[0])},{round(colour[1])},{round(colour[2])})" />'
        for position, colour in enumerate(ramp)
    )


def _linear_gradient(
    samples: list[tuple[float, float, int, int, int]],
    *,
    gradient_id: str,
    max_score: float,
    min_variance: float,
) -> str | None:
    """Fit a linear colour ramp and return a `<linearGradient>` definition.

    Returns `None` when the region is flat or the ramp does not explain the
    variation. Used for the background and for individual colour layers, so a
    band of a gradient logo carries a real gradient instead of one flat shade.
    """
    if len(samples) < 20:
        return None
    mean_rgb, variance = _sample_stats(samples)
    if variance / (len(samples) * 3.0) < min_variance:
        return None

    best: tuple[float, tuple[float, float], tuple[float, float, float, float]] | None = None
    for direction, endpoints in _GRADIENT_DIRECTIONS:
        projections = [sample[0] * direction[0] + sample[1] * direction[1] for sample in samples]
        if max(projections) - min(projections) < 1e-6:
            continue
        score = _gradient_score(samples, projections, variance)
        if best is None or score < best[0]:
            best = (score, direction, endpoints)
    if best is None or best[0] > max_score:
        return None

    _, direction, endpoints = best
    projections = [sample[0] * direction[0] + sample[1] * direction[1] for sample in samples]
    low, high = min(projections), max(projections)
    stops = _render_stops(_bin_ramp(samples, projections, 5, low, high, mean_rgb), 5)
    x1, y1, x2, y2 = endpoints
    return (
        f'<linearGradient id="{gradient_id}" '
        f'x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}">{stops}</linearGradient>'
    )


def _paths_from_mask(
    flat: bytearray,
    width: int,
    height: int,
    scale_x: float,
    scale_y: float,
    area_floor: float,
    simplify_tolerance: float,
    native_options: NativeOptions | None,
) -> tuple[list[str], int]:
    """Fit native paths for one mask; returns path data and ring count."""
    box = _bbox(flat, width, height)
    if box is None:
        return [], 0
    rings = stitch(segments_flat(flat, width, height, box))
    requests = [request for request, _area in _ring_requests(
        rings, scale_x, scale_y, area_floor, simplify_tolerance
    )]
    if not requests:
        return [], 0
    try:
        batch = reconstruct_contours(requests, options=native_options)
    except VectorizeError as exc:
        raise ColorTraceError(str(exc)) from exc
    paths: list[str] = []
    for result in batch.results:
        path = shape_to_path(result.svg)
        if path:
            paths.append(path)
    return paths, len(requests)


def _region_gradients(
    processed: Image.Image,
    background: bytearray,
    width: int,
    height: int,
    scale_x: float,
    scale_y: float,
    area_floor: float,
    simplify_tolerance: float,
    native_options: NativeOptions | None,
) -> tuple[list[str], str, list[ColorLayer], bytearray | None, int]:
    """Fit one real gradient per large connected foreground component.

    A gradient logo is often several separate shapes (a warm circle, a cool
    rectangle). The whole-foreground fit cannot explain both, so each large
    component gets its own ramp. Components that do not fit stay in the flat
    palette pipeline and are removed from it only when a gradient wins.
    """
    size = width * height
    visited = bytearray(size)
    gradient_mask = bytearray(size)
    pixels_rgb = processed.convert("RGB").load()
    assert pixels_rgb is not None
    minimum_area = max(area_floor, int(0.003 * size))
    parts: list[str] = []
    definitions: list[str] = []
    layers: list[ColorLayer] = []
    shape_count = 0
    found = 0

    for start in range(size):
        if background[start] or visited[start]:
            continue
        visited[start] = 1
        stack = [start]
        pixels = array("i")
        while stack:
            index = stack.pop()
            pixels.append(index)
            x = index % width
            y = index // width
            if x > 0 and not background[index - 1] and not visited[index - 1]:
                visited[index - 1] = 1
                stack.append(index - 1)
            if x + 1 < width and not background[index + 1] and not visited[index + 1]:
                visited[index + 1] = 1
                stack.append(index + 1)
            if y > 0 and not background[index - width] and not visited[index - width]:
                visited[index - width] = 1
                stack.append(index - width)
            if y + 1 < height and not background[index + width] and not visited[index + width]:
                visited[index + width] = 1
                stack.append(index + width)

        if len(pixels) < minimum_area:
            continue
        mask = bytearray(size)
        for index in pixels:
            mask[index] = 1
        step = max(1, len(pixels) // 3000)
        samples = []
        for index in pixels[::step]:
            x = index % width
            y = index // width
            if x < 2 or y < 2 or x + 2 >= width or y + 2 >= height:
                continue
            # Skip anti-aliased boundary pixels: they are blends with the
            # background and would pull the end stops toward white.
            if not (
                mask[index - 1]
                and mask[index + 1]
                and mask[index - width]
                and mask[index + width]
                and mask[index - width - 1]
                and mask[index - width + 1]
                and mask[index + width - 1]
                and mask[index + width + 1]
            ):
                continue
            red, green, blue = cast(tuple[int, int, int], pixels_rgb[x, y])
            samples.append((x * scale_x, y * scale_y, red, green, blue))
        gradient_id = f"vf-region-{found}"
        gradient = _linear_gradient(
            samples,
            gradient_id=gradient_id,
            max_score=0.10,
            min_variance=4.0,
        )
        if gradient is None:
            continue
        paths, ring_count = _paths_from_mask(
            mask,
            width,
            height,
            scale_x,
            scale_y,
            area_floor,
            simplify_tolerance,
            native_options,
        )
        if not paths:
            continue
        path_data = " ".join(paths)
        fill = f"url(#{gradient_id})"
        parts.append(f'<path d="{path_data}" fill="{fill}" fill-rule="evenodd" />')
        definitions.append(gradient)
        mean = cast(
            tuple[int, int, int],
            tuple(
                round(sum(sample[channel] for sample in samples) / len(samples))
                for channel in (2, 3, 4)
            ),
        )
        layers.append(
            ColorLayer(
                color=_hex(mean),
                pixels=int(len(pixels) * scale_x * scale_y),
                rings=ring_count,
                shapes=len(paths),
                path_data=path_data,
                fill=fill,
                defs=gradient,
            )
        )
        for index in pixels:
            gradient_mask[index] = 1
        shape_count += len(paths)
        found += 1
        if found >= 8:
            break

    return parts, "".join(definitions), layers, gradient_mask if found else None, shape_count


def _mask_iou(left: Image.Image, right: Image.Image) -> float:
    intersection = ImageChops.logical_and(left, right).histogram()[255]
    union = ImageChops.logical_or(left, right).histogram()[255]
    return intersection / union if union else 1.0


def _fit_full_circle(mask: Image.Image) -> tuple[float, float, float] | None:
    """Fit a circle to a filled mask whose boundary should be one full circle."""
    width, height = mask.size
    raw = mask.convert("L").tobytes()
    points = boundary_pixels(raw, width, height)
    if len(points) < 40:
        return None
    try:
        centre_x, centre_y, radius = kasa_circle(points)
    except ValueError:
        return None
    if radius < 8:
        return None
    residual = sum(
        abs(math.hypot(x - centre_x, y - centre_y) - radius) for x, y in points
    ) / len(points)
    if residual > max(1.5, 0.03 * radius):
        return None
    angles = sorted(math.atan2(y - centre_y, x - centre_x) for x, y in points)
    gaps = [
        (angles[(index + 1) % len(angles)] - angles[index]) % (2 * math.pi)
        for index in range(len(angles))
    ]
    if max(gaps, default=0.0) > 0.7:
        return None
    area = sum(1 for value in raw if value)
    expected = math.pi * radius * radius
    if expected <= 0 or abs(area - expected) / expected > 0.12:
        return None
    return centre_x, centre_y, radius


def _blend_alpha(
    bottom: tuple[int, int, int],
    top_visible: tuple[int, int, int],
    overlap: tuple[int, int, int],
    background: tuple[int, int, int],
) -> tuple[float, tuple[int, int, int], float] | None:
    """Solve the top paint and alpha from its visible and overlap colours.

    The top circle is seen over two backdrops: the opaque bottom circle in the
    overlap and the page background outside it. Subtracting the two equations
    gives alpha without knowing the top paint; the paint then follows.
    """
    ratios = []
    for channel in range(3):
        denominator = background[channel] - bottom[channel]
        if abs(denominator) > 25:
            ratios.append(
                1.0 - (top_visible[channel] - overlap[channel]) / denominator
            )
    if not ratios:
        return None
    ratios.sort()
    alpha = ratios[len(ratios) // 2]
    if not 0.08 <= alpha <= 0.92:
        return None
    top: list[float] = []
    for channel in range(3):
        value = (top_visible[channel] - (1 - alpha) * background[channel]) / alpha
        if value < -1 or value > 256:
            return None
        top.append(min(255.0, max(0.0, value)))
    residual = max(
        abs(
            alpha * top[channel]
            + (1 - alpha) * bottom[channel]
            - overlap[channel]
        )
        for channel in range(3)
    )
    if residual > 20:
        return None
    return alpha, (round(top[0]), round(top[1]), round(top[2])), residual


def _overlap_blends(
    processed: Image.Image,
    quantized: Image.Image,
    palette: Sequence[tuple[int, int, int]],
    counts: dict[int, int],
    background: set[int],
    width: int,
    height: int,
    scale_x: float,
    scale_y: float,
    area_floor: float,
) -> tuple[list[str], str, list[ColorLayer], bytes | None, int]:
    """Recognise two overlapping full circles whose intersection is a blend.

    The visible artwork has three colours: A only, B only and the overlap O.
    If A+O and B+O are both full circles and A intersects B exactly in O, the
    original objects were two circles with alpha compositing. Emit both as
    full native circles; B gets a mask that is alpha inside A and opaque
    outside, which reproduces the blend without clipping either object.
    """
    minimum = max(area_floor, 0.004 * width * height)
    candidates = [
        index
        for index in sorted(counts, key=lambda item: -counts[item])
        if index not in background and counts[index] >= minimum
    ][:7]
    if len(candidates) < 3:
        return [], "", [], None, 0

    data = quantized.tobytes()
    background_rgb = _border_color(processed) or (255, 255, 255)
    tables = {
        index: bytes(1 if value == index else 0 for value in range(256))
        for index in candidates
    }
    masks: dict[int, bytearray] = {
        index: bytearray(data.translate(tables[index])) for index in candidates
    }
    smalls: dict[int, Image.Image] = {}
    fulls: dict[int, Image.Image] = {}
    means: dict[int, tuple[int, int, int]] = {}
    boxes: dict[int, tuple[int, int, int, int] | None] = {}
    level = bytes(255 if value else 0 for value in range(256))
    for index, flat in masks.items():
        image = Image.frombytes("L", (width, height), bytes(flat).translate(level))
        small = image.resize((256, 256), Image.Resampling.NEAREST).convert("1")
        smalls[index] = small
        fulls[index] = image
        means[index] = cast(
            tuple[int, int, int],
            tuple(round(value) for value in ImageStat.Stat(processed, mask=image).mean),
        )
        boxes[index] = small.getbbox()

    def touches(first: int, second: int) -> bool:
        left_a, right_a = boxes.get(first), boxes.get(second)
        if left_a is None or right_a is None:
            return False
        return not (
            left_a[2] <= right_a[0]
            or right_a[2] <= left_a[0]
            or left_a[3] <= right_a[1]
            or right_a[3] <= left_a[1]
        )

    best: dict | None = None
    for first in candidates:
        for second in candidates:
            if second <= first:
                continue
            for overlap in candidates:
                if overlap in (first, second):
                    continue
                if not touches(first, overlap) or not touches(second, overlap):
                    continue
                union_first = ImageChops.logical_or(smalls[first], smalls[overlap])
                union_second = ImageChops.logical_or(smalls[second], smalls[overlap])
                union_first_raw = union_first
                union_second_raw = union_second
                union_first = (
                    union_first.convert("L")
                    .filter(ImageFilter.MaxFilter(3))
                    .convert("1")
                )
                union_second = (
                    union_second.convert("L")
                    .filter(ImageFilter.MaxFilter(3))
                    .convert("1")
                )
                circle_first = _fit_full_circle(union_first)
                circle_second = _fit_full_circle(union_second)
                if circle_first is None or circle_second is None:
                    continue
                intersection = ImageChops.logical_and(union_first_raw, union_second_raw)
                score_iou = _mask_iou(intersection, smalls[overlap])
                if score_iou < 0.88:
                    continue
                alpha_first = _blend_alpha(
                    means[first], means[second], means[overlap], background_rgb
                )
                alpha_second = _blend_alpha(
                    means[second], means[first], means[overlap], background_rgb
                )
                choices = []
                if alpha_first is not None:
                    choices.append(
                        (alpha_first[2], second, first, alpha_first[0], alpha_first[1])
                    )
                if alpha_second is not None:
                    choices.append(
                        (alpha_second[2], first, second, alpha_second[0], alpha_second[1])
                    )
                if not choices:
                    continue
                residual, top, bottom, alpha, top_paint = min(
                    choices, key=lambda item: item[0]
                )
                score = counts[overlap] * score_iou - residual * 100.0
                if best is None or score > best["score"]:
                    best = {
                        "score": score,
                        "first": first,
                        "second": second,
                        "overlap": overlap,
                        "top": top,
                        "bottom": bottom,
                        "alpha": alpha,
                        "top_paint": top_paint,
                        "circle_top": circle_first if top == first else circle_second,
                        "circle_bottom": circle_first if bottom == first else circle_second,
                    }

    if best is None:
        return [], "", [], None, 0

    factor_x = (width / 256.0) * scale_x
    factor_y = (height / 256.0) * scale_y
    factor = (factor_x + factor_y) / 2.0
    bottom_x, bottom_y, bottom_r = best["circle_bottom"]
    top_x, top_y, top_r = best["circle_top"]
    bottom_x *= factor_x
    bottom_y *= factor_y
    bottom_r *= factor
    top_x *= factor_x
    top_y *= factor_y
    top_r *= factor
    alpha = float(best["alpha"])
    bottom_index, top_index = int(best["bottom"]), int(best["top"])
    bottom_colour = _hex(means[bottom_index])
    top_colour = _hex(tuple(best["top_paint"]))
    bottom_element = (
        f'<circle cx="{bottom_x:g}" cy="{bottom_y:g}" r="{bottom_r:g}" fill="{bottom_colour}" />'
    )
    top_element = (
        f'<circle cx="{top_x:g}" cy="{top_y:g}" r="{top_r:g}" fill="{top_colour}" '
        f'fill-opacity="{alpha:.3f}" />'
    )
    overlap_mask_int = 0
    for index in (best["first"], best["second"], best["overlap"]):
        overlap_mask_int |= int.from_bytes(masks[index], "big")
    overlap_mask = overlap_mask_int.to_bytes(width * height, "big")
    layers = [
        ColorLayer(
            color=bottom_colour,
            pixels=counts[bottom_index],
            rings=1,
            shapes=1,
            path_data=circle_to_path(bottom_x, bottom_y, bottom_r, IDENTITY),
            fill=bottom_colour,
            element=bottom_element,
        ),
        ColorLayer(
            color=top_colour,
            pixels=counts[top_index],
            rings=1,
            shapes=1,
            path_data=circle_to_path(top_x, top_y, top_r, IDENTITY),
            fill=top_colour,
            element=top_element,
        ),
    ]
    return [bottom_element, top_element], "", layers, overlap_mask, 2


def _source_colours(
    source: Image.Image, quantized: Image.Image, indices: Iterable[int]
) -> dict[int, tuple[int, int, int]]:
    """The colour each layer really has in the picture.

    A palette entry of the quantizer is only an estimate (#f5b83d came out as
    #ffbe3d). The median of the layer's own pixels is exact for flat artwork
    and ignores the mixed pixels along the edges.
    """
    colours: dict[int, tuple[int, int, int]] = {}
    for index in indices:
        mask = quantized.point([255 if value == index else 0 for value in range(256)], "L")
        histogram = source.histogram(mask)
        channels = []
        for start in (0, 256, 512):
            channel = histogram[start : start + 256]
            half = sum(channel) / 2
            seen = 0
            for value, count in enumerate(channel):
                seen += count
                if seen >= half:
                    channels.append(value)
                    break
        colours[index] = (channels[0], channels[1], channels[2])
    return colours


def _adaptive_palette_size(image: Image.Image) -> int:
    """Palette size from colour diversity and edge density.

    Flat logos need fewer colours than detailed illustrations; a busy image
    gets more entries before the merge steps, a smooth gradient gets fewer
    because the region fitter handles it as a real ramp.
    """
    small = image.convert("RGB").resize((192, 192), Image.Resampling.BILINEAR)
    quantized = small.quantize(colors=32, method=Image.Quantize.MAXCOVERAGE)
    colours = quantized.getcolors(32) or []
    total = sum(count for count, _ in colours)
    significant = sum(1 for count, _ in colours if total and count / total >= 0.01)
    edge_data = small.convert("L").filter(ImageFilter.FIND_EDGES).tobytes()
    edge_share = sum(1 for value in edge_data if value > 40) / len(edge_data)
    # A floor of 12 measured best on the corpus (F1 0.909, fewest shapes,
    # MAE within 0.04 of both 8 and 16); the default 16 still applies when
    # the caller passes an explicit count.
    return max(12, min(32, 8 + significant + int(edge_share * 24)))


def _foreground_gradient(
    processed: Image.Image,
    quantized: Image.Image,
    background: set[int],
    width: int,
    height: int,
) -> tuple[str, str, tuple[int, int, int]] | None:
    """One multi-stop gradient for the whole foreground, if it truly fits.

    A gradient wordmark ("Flow") is traced as a dozen flat colour bands. A
    single linear multi-stop gradient explains all of them, so the whole
    foreground can become one compound shape with one real gradient. A logo
    with several brand colours fails this fit and keeps its colour layers.
    """
    data = quantized.tobytes()
    pixels = processed.convert("RGB")
    step = max(1, max(width, height) // 420)
    samples: list[tuple[float, float, int, int, int]] = []
    for y in range(0, height, step):
        row = y * width
        for x in range(0, width, step):
            if data[row + x] not in background:
                red, green, blue = cast(tuple[int, int, int], pixels.getpixel((x, y)))
                samples.append((float(x), float(y), red, green, blue))
    if len(samples) < 150:
        return None

    _mean_rgb, variance = _sample_stats(samples)
    if variance / (len(samples) * 3.0) < 4.0:
        return None

    bins = 8
    best: (
        tuple[
            float,
            tuple[float, float],
            tuple[float, float, float, float],
            list[tuple[float, float, float] | None],
        ]
        | None
    ) = None
    for direction, endpoints in _GRADIENT_DIRECTIONS:
        projections = [sample[0] * direction[0] + sample[1] * direction[1] for sample in samples]
        low, high = min(projections), max(projections)
        span = high - low
        if span < 1e-6:
            continue
        sums = [[0.0, 0.0, 0.0] for _ in range(bins)]
        counts = [0] * bins
        for sample, projection in zip(samples, projections, strict=True):
            position = min(bins - 1, int((projection - low) / span * bins))
            counts[position] += 1
            for channel in range(3):
                sums[position][channel] += sample[channel + 2]
        populated = sum(1 for count in counts if count)
        if populated < 4:
            continue
        colours: list[tuple[float, float, float] | None] = [
            (
                cast(
                    tuple[float, float, float],
                    tuple(
                        value / counts[position] if counts[position] else 0.0
                        for value in sums[position]
                    ),
                )
                if counts[position]
                else None
            )
            for position in range(bins)
        ]
        last: tuple[float, float, float] | None = None
        for position in range(bins):
            if colours[position] is None:
                colours[position] = last
            else:
                last = colours[position]
        first = next((colour for colour in colours if colour is not None), None)
        if first is None:
            continue
        for position in range(bins):
            if colours[position] is None:
                colours[position] = first

        labs = [
            _oklab(
                (
                    round(colour[0]),
                    round(colour[1]),
                    round(colour[2]),
                )
            )
            for colour in colours
            if colour is not None
        ]
        gaps = [
            sum((labs[index][channel] - labs[index + 1][channel]) ** 2 for channel in range(3))
            ** 0.5
            for index in range(len(labs) - 1)
        ]
        # A hard step between two brand colours is not a gradient, even when
        # eight stops can reproduce it. Smooth ramps step gently at every bin.
        if max(gaps, default=0.0) > 0.2:
            continue

        residual = 0.0
        for sample, projection in zip(samples, projections, strict=True):
            position = min(bins - 1, int((projection - low) / span * bins))
            colour = colours[position]
            assert colour is not None
            for channel in range(3):
                residual += (sample[channel + 2] - colour[channel]) ** 2
        score = residual / max(variance, 1e-9)
        if best is None or score < best[0]:
            best = (score, direction, endpoints, colours)

    if best is None or best[0] > 0.18:
        return None

    _, _direction, endpoints, raw_colours = best
    resolved: list[tuple[float, float, float]] = [
        colour if colour is not None else (0.0, 0.0, 0.0) for colour in raw_colours
    ]
    stops = _render_stops(resolved, bins)
    x1, y1, x2, y2 = endpoints
    gradient = (
        '<linearGradient id="vf-artwork" '
        f'x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}">{stops}</linearGradient>'
    )
    middle = resolved[len(resolved) // 2]
    representative = (
        round(middle[0]),
        round(middle[1]),
        round(middle[2]),
    )
    return gradient, "url(#vf-artwork)", representative


def _background_markup(
    processed: Image.Image,
    quantized: Image.Image,
    background: set[int],
    width: int,
    height: int,
    scale_x: float,
    scale_y: float,
    fallback: str,
) -> str:
    """Flat rect or a fitted linear/radial gradient for the background.

    AI logos usually sit on a smooth dark gradient or a radial glow. Painting
    it as one flat colour loses the depth; painting every quantized band as a
    traced layer produces the banding users see as "bad colours". One real
    gradient is exact, editable and small.
    """
    data = quantized.tobytes()
    pixels = processed.convert("RGB")
    step = max(1, max(width, height) // 300)
    samples: list[tuple[float, float, int, int, int]] = []
    for y in range(0, height, step):
        row = y * width
        for x in range(0, width, step):
            if data[row + x] in background:
                red, green, blue = cast(tuple[int, int, int], pixels.getpixel((x, y)))
                samples.append((float(x), float(y), red, green, blue))
    output_width = width * scale_x
    output_height = height * scale_y
    if len(samples) < 60:
        return (
            f'<rect width="{output_width:g}" height="{output_height:g}" '
            f'fill="{fallback}" />'
        )

    mean_rgb, variance = _sample_stats(samples)
    if variance / (len(samples) * 3.0) < 4.0:
        return (
            f'<rect width="{output_width:g}" height="{output_height:g}" '
            f'fill="{fallback}" />'
        )

    best_linear: tuple[float, tuple[float, float], tuple[float, float, float, float]] | None = None
    for direction, endpoints in _GRADIENT_DIRECTIONS:
        projections = [sample[0] * direction[0] + sample[1] * direction[1] for sample in samples]
        if max(projections) - min(projections) < 1e-6:
            continue
        score = _gradient_score(samples, projections, variance)
        if best_linear is None or score < best_linear[0]:
            best_linear = (score, direction, endpoints)

    # Radial glow: search a coarse centre grid on a smaller sample so the
    # search stays cheap. A vignette is very common around AI logo marks.
    fit_samples = samples
    if len(fit_samples) > 2500:
        stride = len(fit_samples) // 2500
        fit_samples = fit_samples[::stride]
    best_radial: tuple[float, float, float, float] | None = None
    flat_error = (
        sum(
            (sample[channel] - mean_rgb[channel - 2]) ** 2
            for sample in fit_samples
            for channel in (2, 3, 4)
        )
        / (len(fit_samples) * 3.0)
    )
    for fx in (0.15, 0.3, 0.5, 0.7, 0.85):
        for fy in (0.15, 0.3, 0.5, 0.7, 0.85):
            centre_x, centre_y = width * fx, height * fy
            projections = [
                ((sample[0] - centre_x) ** 2 + (sample[1] - centre_y) ** 2) ** 0.5
                for sample in fit_samples
            ]
            score = _gradient_score(fit_samples, projections, variance)
            high = max(projections)
            ramp = _bin_ramp(fit_samples, projections, 5, 0.0, max(high, 1e-9), mean_rgb)
            if not _ramp_is_monotonic(ramp):
                continue
            radial_error = 0.0
            for sample, projection in zip(fit_samples, projections, strict=True):
                position = min(4, int(projection / max(high, 1e-9) * 5.0))
                for channel in (2, 3, 4):
                    radial_error += (sample[channel] - ramp[position][channel - 2]) ** 2
            radial_error /= len(fit_samples) * 3.0
            if radial_error >= flat_error * 0.9:
                continue
            if best_radial is None or radial_error < best_radial[0]:
                best_radial = (radial_error, centre_x, centre_y, score)

    average_variance = variance / (len(samples) * 3.0)
    if (
        best_radial is not None
        and average_variance >= 6.0
        and best_radial[3] < 0.25
    ):
        _error, centre_x, centre_y, score = best_radial
        projections = [
            ((sample[0] - centre_x) ** 2 + (sample[1] - centre_y) ** 2) ** 0.5
            for sample in samples
        ]
        high = max(projections)
        ramp = _bin_ramp(samples, projections, 5, 0.0, max(high, 1e-9), mean_rgb)
        stops = _render_stops(ramp, 5)
        if _ramp_is_monotonic(ramp):
            flat_error = sum(
                (sample[channel] - mean_rgb[channel - 2]) ** 2
                for sample in samples
                for channel in (2, 3, 4)
            ) / (len(samples) * 3.0)
            radial_error = 0.0
            for sample, projection in zip(samples, projections, strict=True):
                position = min(4, int(projection / max(high, 1e-9) * 5.0))
                for channel in (2, 3, 4):
                    radial_error += (sample[channel] - ramp[position][channel - 2]) ** 2
            radial_error /= len(samples) * 3.0
            linear_error = (
                best_linear[0] * variance / (len(samples) * 3.0)
                if best_linear is not None
                else float("inf")
            )
            if radial_error < flat_error * 0.9 and radial_error < linear_error * 0.95:
                radius = max(high, 1e-9) * max(scale_x, scale_y)
                return (
                    '<defs><radialGradient id="vf-background" gradientUnits="userSpaceOnUse" '
                    f'cx="{centre_x * scale_x:g}" cy="{centre_y * scale_y:g}" r="{radius:g}">'
                    + "".join(stops)
                    + '</radialGradient></defs>'
                    + f'<rect width="{output_width:g}" height="{output_height:g}" '
                    f'fill="url(#vf-background)" />'
                )

    gradient = _linear_gradient(
        samples,
        gradient_id="vf-background",
        max_score=0.08,
        min_variance=4.0,
    )
    if gradient is None:
        return (
            f'<rect width="{output_width:g}" height="{output_height:g}" '
            f'fill="{fallback}" />'
        )
    return (
        f"<defs>{gradient}</defs>"
        f'<rect width="{output_width:g}" height="{output_height:g}" '
        f'fill="url(#vf-background)" />'
    )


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


def _erase_regions(
    image: Image.Image,
    boxes: Sequence[tuple[int, int, int, int]],
    original_size: tuple[int, int],
) -> Image.Image:
    """Blank boxes (source coordinates) with the colour around them.

    Used for text emitted as a real font element: those pixels must not also
    become traced shapes. The fill is the median of a thin ring just outside
    the box, which follows a gradient background well enough.
    """
    scale_x = image.width / original_size[0]
    scale_y = image.height / original_size[1]
    pixels = image.load()
    assert pixels is not None
    for x, y, width, height in boxes:
        left = max(0, round(x * scale_x) - 2)
        top = max(0, round(y * scale_y) - 2)
        right = min(image.width, round((x + width) * scale_x) + 2)
        bottom = min(image.height, round((y + height) * scale_y) + 2)
        if right <= left or bottom <= top:
            continue
        ring: list[tuple[int, ...]] = []
        for xx in range(left, right):
            for yy in (top - 2, bottom + 1):
                if 0 <= yy < image.height:
                    ring.append(cast(tuple[int, ...], pixels[xx, yy]))
        for yy in range(top, bottom):
            for xx in (left - 2, right + 1):
                if 0 <= xx < image.width:
                    ring.append(cast(tuple[int, ...], pixels[xx, yy]))
        fallback = cast(tuple[int, ...], pixels[0, 0])
        if ring:
            channels = len(fallback)
            fill = tuple(
                sorted(sample[channel] for sample in ring)[len(ring) // 2]
                for channel in range(channels)
            )
        else:
            fill = fallback
        image.paste(fill, (left, top, right, bottom))
    return image


def trace_colors(
    path: str | Path,
    options: ColorTraceOptions | None = None,
) -> ColorTraceResult:
    """Reconstruct a raster image as colour-filled vector layers.

    ``options.erase_regions`` (x, y, width, height in source pixels) blanks
    regions - such as text that is replaced by a real font element in
    ``options.text_markup`` - before quantization, so they are not traced as
    blobs.
    """
    config = options or ColorTraceOptions()
    colors = config.colors
    max_side = config.max_side
    min_area = config.min_area
    min_area_ratio = config.min_area_ratio
    simplify_tolerance = config.simplify_tolerance
    denoise = config.denoise
    merge_distance = config.merge_distance
    min_color_share = config.min_color_share
    background = config.background
    transparent = config.transparent
    gradients = config.gradients
    centerline = config.centerline
    centerline_max_width = config.centerline_max_width
    quantize_method = config.quantize_method
    clean_masks = config.clean_masks
    native_options = config.native_options
    erase_regions = config.erase_regions
    text_markup = config.text_markup
    if not native_options:
        # Colour layers are fragments of one artwork: snapping a fragment
        # opens a crack between fills. Direct callers get the production
        # behaviour instead of the mono-oriented CLI default.
        native_options = {"design_passes": False}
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

    if erase_regions:
        processed = _erase_regions(
            processed, erase_regions, (original_width, original_height)
        )

    if denoise >= 3:
        # JPEG and AI-generated images are full of single-pixel noise; without
        # this every speckle becomes its own ring.
        processed = processed.filter(ImageFilter.MedianFilter(size=denoise))

    if colors == 0:
        colors = _adaptive_palette_size(processed)

    # MAXCOVERAGE keeps rare high-contrast colours (white wordmarks, brand
    # accents). MEDIANCUT spends the palette on the dominant background and
    # averaged white text into the surrounding glow (measured: #fbfcfc -> #6c8284).
    quantized = processed.quantize(colors=colors, method=quantize)
    if colors < 64 and _is_line_art(quantized):
        # Dark ink on light paper: quantize finer, then let the merge steps
        # collapse the anti-aliasing greys back to the ink and paper colours.
        quantized = processed.quantize(colors=min(64, colors * 2), method=quantize)
    quantized, palette, _merged_counts = _merge_palette(quantized, merge_distance)
    quantized, _similar_counts = _merge_similar_colors(quantized, palette)
    quantized, counts = _merge_rare_colors(
        quantized, palette, min_share=min_color_share
    )
    quantized, distinct = split_flat_shades(
        processed, quantized, palette, min_share=min_color_share, max_labels=colors
    )
    if distinct:
        counts = {
            index: count for index, count in enumerate(quantized.histogram()[:256]) if count
        }

    width, height = quantized.size
    scale_x = original_width / width
    scale_y = original_height / height
    enlarged = max(1, round(width / original_width))
    area_floor = max(min_area, min_area_ratio * original_width * original_height)

    if len(counts) < 2:
        raise ColorTraceError(
            "the image is a single flat colour, so there is no artwork to trace"
        )

    background_index = _border_index(quantized, width, height)
    background_indices = _background_indices(
        quantized, palette, width, height, distinct=distinct
    )
    if len(background_indices) >= len(counts):
        # A very low-contrast image: the perceptual walk connects the whole
        # palette to the border and nothing would be left to trace. Keep only
        # the actual border colour as background so the rest can still be
        # vectorized (a truly flat image still has nothing left and errors).
        background_indices = {background_index} if background_index is not None else set()
    background_pixels = _background_mask(
        quantized.tobytes(),
        palette,
        width,
        height,
        candidates=background_indices,
    )
    background_hex = background
    if background_hex is None:
        border = _border_color(processed)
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

    if transparent:
        background_markup = ""
    elif gradients and background is None:
        background_markup = _background_markup(
            processed,
            quantized,
            background_indices,
            width,
            height,
            scale_x,
            scale_y,
            background_hex,
        )
    else:
        background_markup = (
            f'<rect width="{width * scale_x:g}" height="{height * scale_y:g}" '
            f'fill="{background_hex}" />'
        )

    # Background first: the most common colour at the border of the image.
    order = sorted(counts, key=lambda index: -counts[index])
    source_colours = _source_colours(processed, quantized, order)

    gradient_parts: list[str] = []
    gradient_defs = ""
    gradient_layers: list[ColorLayer] = []
    gradient_mask: bytearray | None = None
    gradient_shapes = 0
    overlap_parts: list[str] = []
    overlap_defs = ""
    overlap_layers: list[ColorLayer] = []
    overlap_mask: bytes | bytearray | None = None
    overlap_shapes = 0
    if gradients:
        artwork = _foreground_gradient(
            processed, quantized, background_indices, width, height
        )
        if artwork is not None:
            gradient_defs, gradient_fill, average = artwork
            union = bytearray(
                1 if not background_pixels[position] else 0
                for position, value in enumerate(quantized.tobytes())
            )
            box = _bbox(union, width, height)
            if box is not None:
                rings = stitch(segments_flat(union, width, height, box))
                union_requests = [
                    request
                    for request, _area in _ring_requests(
                        rings, scale_x, scale_y, area_floor, simplify_tolerance
                    )
                ]
                if union_requests:
                    try:
                        union_batch = reconstruct_contours(
                            union_requests, options=native_options
                        )
                    except VectorizeError as exc:
                        raise ColorTraceError(str(exc)) from exc
                    union_parts = [
                        d
                        for d in (shape_to_path(result.svg) for result in union_batch.results)
                        if d
                    ]
                    merged_union = " ".join(union_parts)
                    if merged_union:
                        svg = (
                            f'<svg xmlns="http://www.w3.org/2000/svg" '
                            f'width="{original_width}" height="{original_height}" '
                            f'viewBox="0 0 {original_width} {original_height}">'
                            + background_markup
                            + f"<defs>{gradient_defs}</defs>"
                            + f'<path d="{merged_union}" fill="{gradient_fill}" '
                            f'fill-rule="evenodd" />'
                            + text_markup
                            + "</svg>"
                        )
                        return ColorTraceResult(
                            svg=svg,
                            width=original_width,
                            height=original_height,
                            background=background_markup,
                            text_markup=text_markup,
                            layers=[
                                ColorLayer(
                                    color=_hex(average),
                                    pixels=int(sum(union) * scale_x * scale_y),
                                    rings=len(union_requests),
                                    shapes=len(union_requests),
                                    path_data=merged_union,
                                    fill=gradient_fill,
                                    defs=gradient_defs,
                                )
                            ],
                            total_shapes=len(union_requests),
                        )

        gradient_parts, gradient_defs, gradient_layers, gradient_mask, gradient_shapes = (
            _region_gradients(
                processed,
                background_pixels,
                width,
                height,
                scale_x,
                scale_y,
                area_floor,
                simplify_tolerance,
                native_options,
            )
        )

    (
        overlap_parts,
        overlap_defs,
        overlap_layers,
        overlap_mask,
        overlap_shapes,
    ) = _overlap_blends(
        processed,
        quantized,
        palette,
        counts,
        background_indices,
        width,
        height,
        scale_x,
        scale_y,
        area_floor,
    )

    requests: list[list[list[float]]] = []
    owners: list[tuple[int, float]] = []
    per_layer: dict[int, int] = {}
    row_data = quantized.tobytes()
    # bytes.translate + one big-int AND per layer is ~14x faster than a
    # per-pixel Python comprehension on a 4M-pixel image.
    background_int = int.from_bytes(background_pixels, "big")
    all_bits = (1 << (8 * len(row_data))) - 1
    keep_layers = all_bits ^ background_int
    excluded_int = 0
    for exclusion in (gradient_mask, overlap_mask):
        if exclusion is not None:
            excluded_int |= int.from_bytes(exclusion, "big")
    if excluded_int:
        keep_layers &= all_bits ^ excluded_int
    layer_tables = {
        index: bytes(1 if value == index else 0 for value in range(256))
        for index in order
    }
    level_table = bytes(255 if value else 0 for value in range(256))
    centerline_parts: list[str] = []
    centerline_layers: list[ColorLayer] = []
    centerline_shapes = 0

    masks: dict[int, bytearray] = {}
    for index in order:
        translated = row_data.translate(layer_tables[index])
        flat = bytearray(
            (int.from_bytes(translated, "big") & keep_layers).to_bytes(
                len(row_data), "big"
            )
        )
        box = _bbox(flat, width, height)
        if box is None:
            continue
        masks[index] = _clean_mask(flat, width, height, box) if clean_masks else flat

    if clean_masks:
        soft_edges(masks, processed, row_data, source_colours, enlarged)
    owned_int = 0
    for flat in masks.values():
        owned_int |= int.from_bytes(flat, "big")
    ones_int = int.from_bytes(b"\x01" * len(row_data), "big")
    unowned = (keep_layers & ones_int & ~owned_int).to_bytes(len(row_data), "big")
    if masks:
        give_owners(masks, unowned, processed, row_data, source_colours)
    # Small details last, so they lie on top of the large areas around them.
    order = sorted((index for index in masks if any(masks[index])), key=lambda i: -masks[i].count(1))

    # Thin strokes are drawn as lines above everything else.
    for index in order:
        flat = masks[index]
        if centerline and counts.get(index, 0) <= 0.15 * width * height:
            from app.engines.centerline import path_markup, stroke_paths

            mask_image = Image.frombytes(
                "L", (width, height), bytes(flat).translate(level_table)
            )
            strokes = stroke_paths(
                mask_image, tolerance=max(0.75, simplify_tolerance)
            )
            width_out = (
                strokes.width * (scale_x + scale_y) / 2 if strokes is not None else 0.0
            )
            if (
                strokes is not None
                and 0 < width_out
                <= centerline_max_width * max(original_width, original_height)
            ):
                rgb = source_colours[index]
                colour = _hex((rgb[0], rgb[1], rgb[2]))
                data = path_markup(strokes.paths, scale_x, scale_y)
                if data:
                    element = (
                        f'<path d="{data}" fill="none" stroke="{colour}" '
                        f'stroke-width="{width_out:.2f}" stroke-linecap="round" '
                        f'stroke-linejoin="round" />'
                    )
                    centerline_parts.append(element)
                    centerline_layers.append(
                        ColorLayer(
                            color=colour,
                            pixels=counts.get(index, 0),
                            rings=0,
                            shapes=len(strokes.paths),
                            path_data=data,
                            fill="none",
                            element=element,
                        )
                    )
                    centerline_shapes += len(strokes.paths)
                    per_layer[index] = 0
                    continue

    filled = [index for index in order if index not in per_layer]
    stacked = extend_under(filled + list(per_layer), masks, (width, height), enlarged)
    for index in filled:
        flat = stacked[index]
        box = _bbox(flat, width, height)
        if box is None:
            continue
        rings = stitch(segments_flat(flat, width, height, box))
        kept_rings = _ring_requests(
            rings, scale_x, scale_y, area_floor, simplify_tolerance
        )
        for request, area in kept_rings:
            requests.append(request)
            owners.append((index, area))
        per_layer[index] = len(kept_rings)

    if not requests and not gradient_parts and not overlap_parts and not centerline_parts:
        raise ColorTraceError(
            "no shapes found; try lowering min_area or raising the colour count"
        )

    try:
        batch = reconstruct_contours(requests, options=native_options)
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
        shapes = groups.get(index)
        if not shapes:
            continue
        data_parts = [d for d in (shape_to_path(s) for s in shapes) if d]
        if not data_parts:
            continue
        rgb = source_colours[index]
        colour = _hex((rgb[0], rgb[1], rgb[2]))
        merged = " ".join(data_parts)
        element = ""
        if len(shapes) == 1:
            try:
                root = DefusedET.fromstring(
                    shapes[0], forbid_dtd=True, forbid_entities=True, forbid_external=True
                )
            except (DefusedET.ParseError, DefusedXmlException):
                root = None
            if root is not None:
                tag = root.tag.rsplit("}", 1)[-1]
                if tag in ("circle", "ellipse", "polygon"):
                    root.set("fill", colour)
                    element = ET.tostring(root, encoding="unicode")
        if element:
            parts.append(element)
        else:
            parts.append(f'<path d="{merged}" fill="{colour}" fill-rule="evenodd" />')
        layers.append(
            ColorLayer(
                color=colour,
                pixels=masks[index].count(1),
                rings=per_layer.get(index, 0),
                shapes=len(shapes),
                path_data=merged,
                fill=colour,
                element=element,
            )
        )
        total_shapes += len(shapes)

    combined_defs = gradient_defs + overlap_defs
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{original_width}" '
        f'height="{original_height}" viewBox="0 0 {original_width} {original_height}">'
        + background_markup
        + (f"<defs>{combined_defs}</defs>" if combined_defs else "")
        + "".join(gradient_parts)
        + "".join(overlap_parts)
        + "".join(parts)
        + "".join(centerline_parts)
        + text_markup
        + "</svg>"
    )
    return ColorTraceResult(
        svg=svg,
        width=original_width,
        height=original_height,
        layers=gradient_layers + overlap_layers + layers + centerline_layers,
        total_shapes=gradient_shapes + overlap_shapes + centerline_shapes + total_shapes,
        background=background_markup,
        text_markup=text_markup,
    )
