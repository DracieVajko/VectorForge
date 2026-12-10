"""Curved and circular text detection.

Tesseract recognises horizontal lines, not letters arranged on an arc. This
module finds letter-like connected components, fits a circle through their
centres, unwraps the annulus into a horizontal strip, reads that strip with
Tesseract and emits one editable ``<text>`` element per glyph with its own
tangent rotation. Everything stays local; no font or image leaves the machine.

The detector is deliberately conservative: it needs at least five similarly
sized components on a plausible circle, a readable OCR result and a curvature
that is actually significant. Straight text keeps the existing horizontal
path in ``reconstruct._text_replacements``.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image

from app.benchmark.metrics import kasa_circle
from app.engines.typography import (
    FontError,
    FontRegion,
    font_style_attributes,
    glyph_advances,
    rank_fonts,
    read_font_info,
    text_mask,
)

MAX_COMPONENTS = 320
MIN_INLIERS = 5
MIN_SPAN = math.radians(18)
MAX_RADIUS_FACTOR = 20.0
MAX_RUNS = 4


@dataclass(frozen=True)
class GlyphComponent:
    """One connected ink component with its bounding box and centroid."""

    area: int
    x0: int
    y0: int
    x1: int
    y1: int
    centroid_x: float
    centroid_y: float

    @property
    def width(self) -> int:
        return self.x1 - self.x0 + 1

    @property
    def height(self) -> int:
        return self.y1 - self.y0 + 1

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        return self.x0, self.y0, self.x1, self.y1


@dataclass(frozen=True)
class ArcCandidate:
    cx: float
    cy: float
    radius: float
    start: float
    end: float
    components: tuple[GlyphComponent, ...]
    residual: float
    median_height: float


@dataclass(frozen=True)
class CurvedRun:
    text: str
    cx: float
    cy: float
    radius: float
    start: float
    end: float
    reading: str  # "top" (increasing angles) or "bottom" (decreasing angles)
    font_size: float
    font_family: str
    font_path: str | None
    fill: str
    box: tuple[int, int, int, int]
    strip: Image.Image


class _UnionFind:
    def __init__(self) -> None:
        self.parent: list[int] = []
        self.rank: list[int] = []

    def add(self) -> int:
        index = len(self.parent)
        self.parent.append(index)
        self.rank.append(0)
        return index

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def union(self, left: int, right: int) -> None:
        root_left, root_right = self.find(left), self.find(right)
        if root_left == root_right:
            return
        if self.rank[root_left] < self.rank[root_right]:
            root_left, root_right = root_right, root_left
        self.parent[root_right] = root_left
        if self.rank[root_left] == self.rank[root_right]:
            self.rank[root_left] += 1


def component_stats(mask: Image.Image) -> list[GlyphComponent]:
    """Connected components of a binary mask using run-length union-find.

    Only runs are visited, so a 2048x2048 logo costs far less than a per-pixel
    flood fill. Returns every component; :func:`glyph_candidates` applies the
    letter-like filter.
    """
    binary = mask.convert("L").point(lambda value: 255 if value >= 128 else 0)
    width, height = binary.size
    data = binary.tobytes()
    union = _UnionFind()
    runs_meta: list[tuple[int, int, int, int, int, float, float]] = []
    previous: list[tuple[int, int, int]] = []
    scratch: list[tuple[int, int, int]] = []

    for y in range(height):
        row = y * width
        x = 0
        scratch.clear()
        while x < width:
            if data[row + x] < 128:
                x += 1
                continue
            start = x
            while x < width and data[row + x] >= 128:
                x += 1
            end = x - 1
            node = union.add()
            count = end - start + 1
            sum_x = (start + end) * count / 2
            runs_meta.append((start, y, end, y, count, sum_x, y * count))
            for previous_start, previous_end, previous_node in previous:
                if previous_end < start:
                    continue
                if previous_start > end:
                    break
                union.union(node, previous_node)
            scratch.append((start, end, node))
        previous = list(scratch)

    aggregated: dict[int, list[float]] = {}
    for index, (x0, y0, x1, y1, area, sum_x, sum_y) in enumerate(runs_meta):
        root = union.find(index)
        entry = aggregated.get(root)
        if entry is None:
            aggregated[root] = [x0, y0, x1, y1, area, sum_x, sum_y]
        else:
            entry[0] = min(entry[0], x0)
            entry[1] = min(entry[1], y0)
            entry[2] = max(entry[2], x1)
            entry[3] = max(entry[3], y1)
            entry[4] += area
            entry[5] += sum_x
            entry[6] += sum_y

    components: list[GlyphComponent] = []
    for x0, y0, x1, y1, area, sum_x, sum_y in aggregated.values():
        components.append(
            GlyphComponent(
                area=int(area),
                x0=int(x0),
                y0=int(y0),
                x1=int(x1),
                y1=int(y1),
                centroid_x=sum_x / area,
                centroid_y=sum_y / area,
            )
        )
    return components


def glyph_candidates(
    components: Sequence[GlyphComponent], width: int, height: int
) -> list[GlyphComponent]:
    """Keep components that could be letters, largest first."""
    sized = [component for component in components if component.height >= 4]
    if not sized:
        return []
    heights = sorted(component.height for component in sized)
    median_height = heights[len(heights) // 2]
    areas = sorted(component.area for component in sized)
    median_area = areas[len(areas) // 2]
    selected: list[GlyphComponent] = []
    for component in sized:
        if component.height < max(5, 0.3 * median_height):
            continue
        if component.height > 0.35 * height:
            continue
        if component.area < max(10, 0.15 * median_area):
            continue
        aspect = component.width / component.height
        if aspect < 0.08 or aspect > 4.0:
            continue
        fill = component.area / (component.width * component.height)
        if fill < 0.06:
            continue
        if (
            component.x0 <= 0
            or component.y0 <= 0
            or component.x1 >= width - 1
            or component.y1 >= height - 1
        ):
            continue
        selected.append(component)
    selected.sort(key=lambda component: component.area, reverse=True)
    return selected[:MAX_COMPONENTS]


def _ordered_angles(
    components: Sequence[GlyphComponent], cx: float, cy: float
) -> tuple[list[GlyphComponent], list[float], float]:
    """Order components around the circle and return a continuous angle span."""
    pairs = sorted(
        (
            (math.atan2(component.centroid_y - cy, component.centroid_x - cx), component)
            for component in components
        ),
        key=lambda pair: pair[0],
    )
    angles = [angle for angle, _ in pairs]
    ordered = [component for _, component in pairs]
    count = len(angles)
    gaps = [
        (angles[(index + 1) % count] - angles[index]) % (2 * math.pi)
        for index in range(count)
    ]
    largest = max(range(count), key=lambda index: gaps[index])
    start_index = (largest + 1) % count
    start_angle = angles[start_index]
    span = 2 * math.pi - gaps[largest]
    continuous: list[float] = []
    for offset in range(count):
        angle = angles[(start_index + offset) % count]
        while angle < start_angle:
            angle += 2 * math.pi
        continuous.append(angle)
    return ordered, continuous, span


def _chord_deviation(components: Sequence[GlyphComponent]) -> float:
    """Largest perpendicular distance of inner centroids from the end chord."""
    if len(components) < 3:
        return 0.0
    first = components[0]
    last = components[-1]
    dx = last.centroid_x - first.centroid_x
    dy = last.centroid_y - first.centroid_y
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return 0.0
    return max(
        abs((component.centroid_x - first.centroid_x) * dy
            - (component.centroid_y - first.centroid_y) * dx) / length
        for component in components
    )


def detect_arcs(
    components: Sequence[GlyphComponent], image_width: int, image_height: int
) -> list[ArcCandidate]:
    """Find circles through letter-like components (best candidates first)."""
    candidates = list(components)
    if len(candidates) < MIN_INLIERS:
        return []
    heights = sorted(component.height for component in candidates)
    median_height = heights[len(heights) // 2] or 1.0
    min_radius = 1.8 * median_height
    max_radius = min(MAX_RADIUS_FACTOR * median_height, 1.5 * max(image_width, image_height))
    found: list[ArcCandidate] = []

    for index, anchor in enumerate(candidates):
        nearest = sorted(
            (
                (math.hypot(other.centroid_x - anchor.centroid_x, other.centroid_y - anchor.centroid_y), other)
                for other in candidates
                if other is not anchor
            ),
            key=lambda pair: pair[0],
        )[:8]
        points = [(anchor.centroid_x, anchor.centroid_y)] + [
            (component.centroid_x, component.centroid_y) for _, component in nearest
        ]
        for triple in combinations(points, 3):
            try:
                cx, cy, radius = kasa_circle(triple)
            except ValueError:
                continue
            if not min_radius <= radius <= max_radius:
                continue
            tolerance = max(2.5, 0.02 * radius)
            inliers = [
                component
                for component in candidates
                if abs(
                    math.hypot(component.centroid_x - cx, component.centroid_y - cy) - radius
                )
                <= tolerance
            ]
            if len(inliers) < MIN_INLIERS:
                continue
            ordered, _angles, span = _ordered_angles(inliers, cx, cy)
            if not MIN_SPAN <= span <= math.radians(340):
                continue
            # A shallow fit through a straight word can still produce a huge
            # circle. Require the arc to visibly bow away from its chord.
            if radius * (1 - math.cos(span / 2)) < 0.3 * median_height:
                continue
            if span <= math.radians(200) and _chord_deviation(ordered) < 0.25 * median_height:
                continue
            heights_in = sorted(component.height for component in ordered)
            local_median = heights_in[len(heights_in) // 2] or 1.0
            filtered = [
                component
                for component in ordered
                if 0.4 * local_median <= component.height <= 2.5 * local_median
            ]
            if len(filtered) < MIN_INLIERS:
                continue
            ordered, angles, span = _ordered_angles(filtered, cx, cy)
            residual = sum(
                abs(
                    math.hypot(component.centroid_x - cx, component.centroid_y - cy)
                    - radius
                )
                for component in ordered
            ) / len(ordered)
            found.append(
                ArcCandidate(
                    cx=cx,
                    cy=cy,
                    radius=radius,
                    start=angles[0],
                    end=angles[-1],
                    components=tuple(ordered),
                    residual=residual,
                    median_height=local_median,
                )
            )

    found.sort(
        key=lambda candidate: len(candidate.components) * 10
        - candidate.residual
        - abs((candidate.end - candidate.start) - math.pi / 2),
        reverse=True,
    )
    unique: list[ArcCandidate] = []
    for candidate in found:
        duplicate = False
        candidate_keys = {(component.x0, component.y0, component.x1, component.y1) for component in candidate.components}
        for accepted in unique:
            distance = math.hypot(candidate.cx - accepted.cx, candidate.cy - accepted.cy)
            accepted_keys = {
                (component.x0, component.y0, component.x1, component.y1)
                for component in accepted.components
            }
            overlap = len(candidate_keys & accepted_keys) / max(1, len(candidate_keys))
            if (
                distance <= 0.12 * max(candidate.radius, accepted.radius)
                and abs(candidate.radius - accepted.radius)
                <= 0.12 * max(candidate.radius, accepted.radius)
            ) or overlap >= 0.6:
                duplicate = True
                break
        if not duplicate:
            unique.append(candidate)
        if len(unique) >= MAX_RUNS * 2:
            break
    return unique


def unwrap_arc(
    image: Image.Image,
    arc: ArcCandidate,
    *,
    direction: str = "increasing",
    radial: str = "outer_first",
) -> Image.Image:
    """Unwrap an annulus segment into a horizontal strip."""
    padding_angle = min(0.4, max(0.04, 1.2 * arc.median_height / max(1.0, arc.radius)))
    sample_start = arc.start - padding_angle
    sample_end = arc.end + padding_angle
    sample_span = sample_end - sample_start
    inner = math.inf
    outer = 0.0
    for component in arc.components:
        for x in (component.x0, component.x1):
            for y in (component.y0, component.y1):
                distance = math.hypot(x - arc.cx, y - arc.cy)
                inner = min(inner, distance)
                outer = max(outer, distance)
    padding = max(2.0, 0.3 * arc.median_height)
    inner = max(0.0, inner - padding)
    outer = max(inner + 4.0, outer + padding)
    width = max(32, int(sample_span * arc.radius))
    height = max(16, int(outer - inner))
    background = 255 if image.mode == "L" else (255, 255, 255)
    strip = Image.new(image.mode, (width, height), background)
    source = image.load()
    target = strip.load()
    image_width, image_height = image.size
    for u in range(width):
        fraction = u / (width - 1) if width > 1 else 0.0
        angle = (
            sample_start + sample_span * fraction
            if direction == "increasing"
            else sample_end - sample_span * fraction
        )
        cos_angle, sin_angle = math.cos(angle), math.sin(angle)
        for v in range(height):
            if radial == "outer_first":
                radius = outer - (outer - inner) * (v / (height - 1) if height > 1 else 0.0)
            else:
                radius = inner + (outer - inner) * (v / (height - 1) if height > 1 else 0.0)
            x = round(arc.cx + radius * cos_angle)
            y = round(arc.cy + radius * sin_angle)
            if 0 <= x < image_width and 0 <= y < image_height:
                target[u, v] = source[x, y]
    return strip


def _read_strip(strip: Image.Image, ocr_engine) -> tuple[str, float]:
    """OCR a horizontal strip; score text by alphanumeric content and confidence."""
    from app.paths import temp_dir

    directory = Path(temp_dir())
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"curved-{uuid.uuid4().hex}.png"
    try:
        strip.save(path)
        regions = ocr_engine.recognize(path)
    finally:
        path.unlink(missing_ok=True)
    if not regions:
        return "", 0.0
    ordered = sorted(regions, key=lambda region: (region.y // 10, region.x))
    text = " ".join(region.text.strip() for region in ordered if region.text.strip())
    text = " ".join(text.split())
    if not text:
        return "", 0.0
    confidence = sum(region.confidence for region in ordered) / len(ordered)
    alphanumeric = sum(character.isalnum() for character in text)
    punctuation = sum(not character.isalnum() and not character.isspace() for character in text)
    digits = sum(character.isdigit() for character in text)
    # Junk OCR scores well on raw character count; penalise stray symbols and
    # digits so a clean reading of the same arc wins over a longer gibberish one.
    return text, max(
        0.0,
        alphanumeric * (0.3 + confidence / 100.0) - 0.75 * punctuation - 1.5 * digits,
    )


def _background_is_light(image: Image.Image) -> bool:
    width, height = image.size
    pixels = [
        image.getpixel((x, y))[:3]
        for x, y in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))
    ]
    luminance = [0.2126 * red + 0.7152 * green + 0.0722 * blue for red, green, blue in pixels]
    return sum(luminance) / len(luminance) >= 128


def _ink_colour(
    image: Image.Image, components: Iterable[GlyphComponent], light_background: bool
) -> str:
    channels: list[tuple[float, float, float]] = []
    for component in components:
        crop = image.crop(
            (
                max(0, component.x0),
                max(0, component.y0),
                min(image.width, component.x1 + 1),
                min(image.height, component.y1 + 1),
            )
        ).convert("RGB")
        colors = crop.getcolors(maxcolors=1 << 16)
        if colors is None:
            colors = crop.resize((32, 32), Image.Resampling.BILINEAR).getcolors(
                maxcolors=1 << 16
            )
        if not colors:
            continue
        colors.sort(
            key=lambda item: 0.2126 * item[1][0]
            + 0.7152 * item[1][1]
            + 0.0722 * item[1][2]
        )
        ordered = colors if light_background else list(reversed(colors))
        total = sum(count for count, _ in ordered)
        wanted = max(1, total // 10)
        taken = 0
        sum_red = sum_green = sum_blue = 0.0
        for count, (red, green, blue) in ordered:
            if taken >= wanted:
                break
            take = min(count, wanted - taken)
            sum_red += red * take
            sum_green += green * take
            sum_blue += blue * take
            taken += take
        if taken:
            channels.append(
                (sum_red / taken, sum_green / taken, sum_blue / taken)
            )
    if not channels:
        return "#111111"
    red = sorted(channel[0] for channel in channels)[len(channels) // 2]
    green = sorted(channel[1] for channel in channels)[len(channels) // 2]
    blue = sorted(channel[2] for channel in channels)[len(channels) // 2]
    return f"#{round(red):02x}{round(green):02x}{round(blue):02x}"


def _font_for_family(fonts: Sequence[str], family: str) -> str | None:
    wanted = family.casefold()
    for path in fonts:
        try:
            if read_font_info(path).family.casefold() == wanted:
                return path
        except FontError:
            continue
    return None


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else 0.0


def detect_curved_text(
    image: Image.Image,
    ocr_engine,
    fonts: Sequence[str],
    font_family: str | None = None,
    *,
    max_runs: int = MAX_RUNS,
) -> list[CurvedRun]:
    """Best-effort detection of text arranged on an arc or circle."""
    if not fonts and not font_family:
        return []
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    mask = text_mask(image)
    components = component_stats(mask)
    candidates = glyph_candidates(components, image.width, image.height)
    arcs = detect_arcs(candidates, image.width, image.height)
    light_background = _background_is_light(image)
    runs: list[CurvedRun] = []

    for arc in arcs:
        if len(runs) >= max_runs:
            break
        best: tuple[float, str, str, str, Image.Image] | None = None
        mean_angle = (arc.start + arc.end) / 2
        if math.sin(mean_angle) < -0.15:
            preferred = [("increasing", "outer_first")]
        elif math.sin(mean_angle) > 0.15:
            preferred = [("decreasing", "inner_first")]
        else:
            preferred = [("increasing", "outer_first"), ("decreasing", "inner_first")]
        fallbacks = [
            (direction, radial)
            for direction in ("increasing", "decreasing")
            for radial in ("outer_first", "inner_first")
            if (direction, radial) not in preferred
        ]
        for direction, radial in preferred + fallbacks:
            strip = unwrap_arc(image, arc, direction=direction, radial=radial)
            text, score = _read_strip(strip, ocr_engine)
            if text and (best is None or score > best[0]):
                best = (score, text, direction, radial, strip)
            if (
                best is not None
                and (direction, radial) in preferred
                and sum(character.isalnum() for character in best[1]) >= 4
            ):
                # The geometric orientation produced readable text; do not let
                # a mirrored variant win on a marginally higher OCR score.
                break
        if best is None:
            continue
        _score, text, _direction, radial, strip = best
        compact = "".join(character for character in text if character.isalnum())
        if len(compact) < 4 or best[0] < 2.0:
            continue
        if abs(len(compact) - len(arc.components)) > max(2, int(0.4 * len(arc.components))):
            # The reading must roughly match the number of glyphs on the arc;
            # otherwise a logo shape was probably misread as text.
            continue
        reading = "top" if radial == "outer_first" else "bottom"

        font_path: str | None = None
        family: str = font_family or ""
        if font_family:
            font_path = _font_for_family(fonts, font_family)
        else:
            strip_mask = text_mask(strip)
            bbox = strip_mask.getbbox()
            tight = strip.crop(bbox) if bbox else strip
            region = FontRegion(
                text=text,
                width=float(tight.width),
                height=float(tight.height),
            )
            ranked = rank_fonts(region, fonts, crop=tight, shortlist=100)
            if not ranked:
                continue
            font_path, _font_score = ranked[0]
            try:
                family = read_font_info(font_path).family
            except FontError:
                family = Path(font_path).stem

        size = max(6.0, arc.median_height * 1.15)
        if font_path:
            try:
                total = sum(glyph_advances(font_path, text, size))
            except FontError:
                total = 0.0
            arc_length = (arc.end - arc.start) * arc.radius
            if total > arc_length * 1.08 and total > 0:
                size = max(6.0, size * arc_length * 1.08 / total)

        baseline = (
            arc.radius - 0.35 * arc.median_height
            if reading == "top"
            else arc.radius + 0.35 * arc.median_height
        )
        boxes = [component.bbox for component in arc.components]
        box = (
            min(item[0] for item in boxes),
            min(item[1] for item in boxes),
            max(item[2] for item in boxes) - min(item[0] for item in boxes),
            max(item[3] for item in boxes) - min(item[1] for item in boxes),
        )
        runs.append(
            CurvedRun(
                text=text,
                cx=arc.cx,
                cy=arc.cy,
                radius=baseline,
                start=arc.start,
                end=arc.end,
                reading=reading,
                font_size=size,
                font_family=family,
                font_path=font_path,
                fill=_ink_colour(image, arc.components, light_background),
                box=box,
                strip=strip,
            )
        )
    return runs


def curved_markup(run: CurvedRun) -> str:
    """One rotated ``<text>`` per glyph so editors keep real editable text."""
    text = run.text
    if not text:
        return ""
    if run.font_path:
        try:
            advances = glyph_advances(run.font_path, text, run.font_size)
        except FontError:
            advances = [0.55 * run.font_size] * len(text)
    else:
        advances = [0.55 * run.font_size] * len(text)
    total = sum(advances)
    if total <= 0:
        return ""
    middle = (run.start + run.end) / 2
    sign = 1.0 if run.reading == "top" else -1.0
    radius = max(1.0, run.radius)
    family = escape(run.font_family, {'"': "&quot;"})
    style = font_style_attributes(run.font_path)
    cursor = 0.0
    parts: list[str] = []
    for character, advance in zip(text, advances, strict=True):
        centre = cursor + advance / 2 - total / 2
        angle = middle + sign * centre / radius
        x = run.cx + radius * math.cos(angle)
        y = run.cy + radius * math.sin(angle)
        rotation = math.degrees(angle) + (90.0 if sign > 0 else -90.0)
        if character.strip():
            parts.append(
                f'<text x="0" y="0" transform="translate({x:.2f} {y:.2f}) '
                f'rotate({rotation:.2f})" text-anchor="middle" '
                f'font-family="{family}" font-size="{run.font_size:.1f}"'
                f'{style} fill="{run.fill}">{escape(character)}</text>'
            )
        cursor += advance
    return "".join(parts)
