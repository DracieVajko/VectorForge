"""Measure colour fidelity of VectorForge vs vtracer on the sample corpus.

Both SVGs are rasterized with a small even-odd path filler (no cairo needed)
at a bounded size and compared with the source image by mean absolute RGB
error. Lower is better; 0 is a perfect match.

Usage: backend/.venv/Scripts/python scripts/compare_colour_fidelity.py
"""

from __future__ import annotations

import math
import re
import sys
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.engines.color_trace import trace_colors
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SAMPLES = ROOT / "testdata" / "samples"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_SIDE = 700
FILL = re.compile(r"fill=\"(#[0-9a-fA-F]{3,8}|url\(#[^)]+\))\"")
TOKEN = re.compile(r"[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")
STEPS = 10


def flatten_path(data: str) -> list[list[tuple[float, float]]]:
    """Flatten absolute and relative M/L/H/V/C/S/Q/T/Z path data."""
    tokens = TOKEN.findall(data)
    polylines: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    cursor = (0.0, 0.0)
    start = (0.0, 0.0)
    previous_control: tuple[float, float] | None = None
    command = ""
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token
            index += 1
            if command in "Zz":
                if current:
                    current.append(start)
                    polylines.append(current)
                    current = []
                cursor = start
            continue
        if not command:
            index += 1
            continue
        upper = command.upper()
        relative = command.islower()

        def numbers(count: int) -> list[float]:
            nonlocal index
            values = [float(tokens[index + i]) for i in range(count)]
            index += count
            return values

        def absolute(
            x: float, y: float, cursor=cursor, relative=relative
        ) -> tuple[float, float]:
            return (cursor[0] + x, cursor[1] + y) if relative else (x, y)

        if upper in ("M", "L", "T"):
            x, y = absolute(*numbers(2))
            if upper == "M":
                if current:
                    polylines.append(current)
                current = [(x, y)]
                start = (x, y)
                command = "l" if relative else "L"  # implicit lineto
            elif upper == "T":
                control = (
                    (2 * cursor[0] - previous_control[0], 2 * cursor[1] - previous_control[1])
                    if previous_control
                    else cursor
                )
                x0, y0 = cursor
                for step in range(1, STEPS + 1):
                    t = step / STEPS
                    u = 1 - t
                    current.append(
                        (
                            u * u * x0 + 2 * u * t * control[0] + t * t * x,
                            u * u * y0 + 2 * u * t * control[1] + t * t * y,
                        )
                    )
                previous_control = control
                cursor = (x, y)
                continue
            else:
                current.append((x, y))
            cursor = (x, y)
            previous_control = None
        elif upper == "H":
            (x,) = numbers(1)
            x = cursor[0] + x if relative else x
            current.append((x, cursor[1]))
            cursor = (x, cursor[1])
            previous_control = None
        elif upper == "V":
            (y,) = numbers(1)
            y = cursor[1] + y if relative else y
            current.append((cursor[0], y))
            cursor = (cursor[0], y)
            previous_control = None
        elif upper in ("C", "S"):
            if upper == "C":
                x1, y1, x2, y2, x, y = numbers(6)
                control1 = absolute(x1, y1)
            else:
                x2, y2, x, y = numbers(4)
                control1 = (
                    (2 * cursor[0] - previous_control[0], 2 * cursor[1] - previous_control[1])
                    if previous_control
                    else cursor
                )
            control2 = absolute(x2, y2)
            end = absolute(x, y)
            x0, y0 = cursor
            for step in range(1, STEPS + 1):
                t = step / STEPS
                u = 1 - t
                current.append(
                    (
                        u**3 * x0 + 3 * u * u * t * control1[0] + 3 * u * t * t * control2[0] + t**3 * end[0],
                        u**3 * y0 + 3 * u * u * t * control1[1] + 3 * u * t * t * control2[1] + t**3 * end[1],
                    )
                )
            previous_control = control2
            cursor = end
        elif upper == "Q":
            x1, y1, x, y = numbers(4)
            control = absolute(x1, y1)
            end = absolute(x, y)
            x0, y0 = cursor
            for step in range(1, STEPS + 1):
                t = step / STEPS
                u = 1 - t
                current.append(
                    (
                        u * u * x0 + 2 * u * t * control[0] + t * t * end[0],
                        u * u * y0 + 2 * u * t * control[1] + t * t * end[1],
                    )
                )
            previous_control = control
            cursor = end
        else:
            index += 1

    if current:
        polylines.append(current)
    return polylines


def parse_colour(value: str) -> tuple[int, int, int] | None:
    if value.startswith("url("):
        return None
    if value.startswith("rgb"):
        numbers = [int(number) for number in re.findall(r"\d+", value)[:3]]
        if len(numbers) == 3:
            return (numbers[0], numbers[1], numbers[2])
        return None
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(character * 2 for character in value)
    if len(value) < 6:
        return None
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _offset(value: str) -> float:
    value = value.strip()
    if value.endswith("%"):
        return float(value[:-1]) / 100.0
    return float(value)


def gradient_definitions(root: ET.Element) -> dict[str, dict]:
    """Every linear/radial gradient with parsed stops and coordinates."""
    definitions: dict[str, dict] = {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in ("linearGradient", "radialGradient"):
            continue
        stops: list[tuple[float, tuple[int, int, int]]] = []
        for stop in element:
            if stop.tag.rsplit("}", 1)[-1] != "stop":
                continue
            colour = parse_colour(stop.attrib.get("stop-color", ""))
            if colour is None:
                continue
            try:
                offset = _offset(stop.attrib.get("offset", "0"))
            except ValueError:
                offset = 0.0
            stops.append((min(1.0, max(0.0, offset)), colour))
        if not stops:
            continue
        stops.sort()
        data: dict = {
            "type": tag,
            "units": element.attrib.get("gradientUnits", "objectBoundingBox"),
            "stops": stops,
        }
        for key in ("x1", "y1", "x2", "y2", "cx", "cy", "r"):
            if key in element.attrib:
                try:
                    data[key] = float(element.attrib[key])
                except ValueError:
                    pass
        definitions[element.attrib.get("id", "")] = data
    return definitions


def _interpolate(stops: list[tuple[float, tuple[int, int, int]]], position: float) -> tuple[int, int, int]:
    if position <= stops[0][0]:
        return stops[0][1]
    if position >= stops[-1][0]:
        return stops[-1][1]
    for (start_offset, start_colour), (end_offset, end_colour) in pairwise(stops):
        if position <= end_offset:
            span = end_offset - start_offset
            fraction = (position - start_offset) / span if span > 1e-9 else 0.0
            return tuple(
                round(start_colour[channel] + (end_colour[channel] - start_colour[channel]) * fraction)
                for channel in range(3)
            )
    return stops[-1][1]


def _gradient_field(
    definition: dict,
    bbox: tuple[float, float, float, float],
    width: int,
    height: int,
    scale: float,
) -> tuple[Image.Image, int, int] | None:
    """Rasterize one gradient over a shape bbox (output pixels)."""
    x0, y0, x1, y1 = bbox
    left = max(0, math.floor(x0))
    top = max(0, math.floor(y0))
    right = min(width, math.ceil(x1))
    bottom = min(height, math.ceil(y1))
    if right <= left or bottom <= top:
        return None
    user_space = definition.get("units") == "userSpaceOnUse"
    box_width, box_height = x1 - x0, y1 - y0
    stops = definition["stops"]

    if definition["type"] == "linearGradient":
        if user_space:
            start_x = definition.get("x1", 0.0) * scale
            start_y = definition.get("y1", 0.0) * scale
            end_x = definition.get("x2", 1.0) * scale
            end_y = definition.get("y2", 0.0) * scale
        else:
            start_x = x0 + box_width * definition.get("x1", 0.0)
            start_y = y0 + box_height * definition.get("y1", 0.0)
            end_x = x0 + box_width * definition.get("x2", 1.0)
            end_y = y0 + box_height * definition.get("y2", 0.0)
        dx, dy = end_x - start_x, end_y - start_y
        denominator = dx * dx + dy * dy

        def position(px: float, py: float) -> float:
            if denominator < 1e-9:
                return 0.0
            return ((px - start_x) * dx + (py - start_y) * dy) / denominator

    else:
        if user_space:
            centre_x = definition.get("cx", 0.0) * scale
            centre_y = definition.get("cy", 0.0) * scale
            radius = definition.get("r", 0.0) * scale
        else:
            centre_x = x0 + box_width * definition.get("cx", 0.5)
            centre_y = y0 + box_height * definition.get("cy", 0.5)
            radius = definition.get("r", 0.5) * max(box_width, box_height)
        radius = max(radius, 1e-9)

        def position(px: float, py: float) -> float:
            return math.hypot(px - centre_x, py - centre_y) / radius

    field_width, field_height = right - left, bottom - top
    field = Image.new("RGB", (field_width, field_height))
    pixels = field.load()
    for y in range(field_height):
        py = top + y + 0.5
        for x in range(field_width):
            pixels[x, y] = _interpolate(stops, min(1.0, max(0.0, position(left + x + 0.5, py))))
    return field, left, top


def _paint_shape(
    canvas: Image.Image,
    mask: Image.Image,
    fill: str,
    bbox: tuple[float, float, float, float],
    definitions: dict[str, dict],
    width: int,
    height: int,
    scale: float,
    paint,
    opacity: float = 1.0,
) -> None:
    def paint_mask(destination: Image.Image) -> Image.Image:
        if opacity >= 0.999:
            return mask
        level = max(0, min(255, round(opacity * 255)))
        return mask.convert("L").point(lambda value: level if value else 0)

    if fill.startswith("url("):
        definition = definitions.get(fill[5:-1])
        if definition is not None:
            result = _gradient_field(definition, bbox, width, height, scale)
            if result is not None:
                field, left, top = result
                crop = paint_mask(mask).crop(
                    (left, top, left + field.width, top + field.height)
                )
                canvas.paste(field, (left, top), crop)
                return
        if definition and definition["stops"]:
            colour = definition["stops"][len(definition["stops"]) // 2][1]
            canvas.paste(paint(colour), mask=paint_mask(mask))
        return
    colour = parse_colour(fill)
    if colour is not None:
        canvas.paste(paint(colour), mask=paint_mask(mask))


def rasterize(
    svg_text: str,
    width: int,
    height: int,
    scale: float,
    background: tuple[int, ...] = (255, 255, 255),
) -> Image.Image:
    root = ET.fromstring(svg_text)
    definitions = gradient_definitions(root)
    mode = "RGBA" if len(background) == 4 else "RGB"
    canvas = Image.new(mode, (width, height), background)

    def paint(colour: tuple[int, int, int]) -> tuple[int, ...]:
        return (*colour, 255) if mode == "RGBA" else colour

    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        attrs = element.attrib
        fill = attrs.get("fill", "none")
        mask: Image.Image | None = None
        bbox: tuple[float, float, float, float] | None = None

        if tag == "path":
            polylines = flatten_path(attrs.get("d", ""))
            if not polylines:
                continue
            mask = Image.new("1", (width, height), 0)
            xs: list[float] = []
            ys: list[float] = []
            for polyline in polylines:
                if len(polyline) < 3:
                    continue
                scaled = [(x * scale, y * scale) for x, y in polyline]
                layer = Image.new("1", (width, height), 0)
                ImageDraw.Draw(layer).polygon(scaled, fill=1)
                mask = ImageChops.logical_xor(mask, layer)
                xs.extend(point[0] for point in scaled)
                ys.extend(point[1] for point in scaled)
            if not xs:
                continue
            bbox = (min(xs), min(ys), max(xs), max(ys))
        elif tag == "polygon":
            raw = [float(v) for v in re.findall(r"-?\d*\.?\d+", attrs.get("points", ""))]
            points = [(raw[i] * scale, raw[i + 1] * scale) for i in range(0, len(raw) - 1, 2)]
            if len(points) < 3:
                continue
            mask = Image.new("1", (width, height), 0)
            ImageDraw.Draw(mask).polygon(points, fill=1)
            bbox = (min(x for x, _ in points), min(y for _, y in points),
                    max(x for x, _ in points), max(y for _, y in points))
        elif tag == "rect":
            x, y = float(attrs.get("x", 0)) * scale, float(attrs.get("y", 0)) * scale
            w, h = float(attrs.get("width", 0)) * scale, float(attrs.get("height", 0)) * scale
            if w < 1 or h < 1:
                continue
            mask = Image.new("1", (width, height), 0)
            ImageDraw.Draw(mask).rectangle([x, y, x + w, y + h], fill=1)
            bbox = (x, y, x + w, y + h)
        elif tag in ("circle", "ellipse"):
            cx, cy = float(attrs.get("cx", 0)) * scale, float(attrs.get("cy", 0)) * scale
            if tag == "circle":
                rx = ry = float(attrs.get("r", 0)) * scale
            else:
                rx, ry = float(attrs.get("rx", 0)) * scale, float(attrs.get("ry", 0)) * scale
            if rx <= 0 or ry <= 0:
                continue
            mask = Image.new("1", (width, height), 0)
            ImageDraw.Draw(mask).ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=1)
            bbox = (cx - rx, cy - ry, cx + rx, cy + ry)
        else:
            continue

        stroke_width = float(attrs.get("stroke-width", 0) or 0) * scale
        stroke_colour = parse_colour(attrs.get("stroke", "none"))
        if tag in ("path", "polygon") and stroke_colour is not None and stroke_width > 0:
            drawer = ImageDraw.Draw(canvas)
            stroke_paint = paint(stroke_colour)
            line_width = max(1, round(stroke_width))
            round_caps = attrs.get("stroke-linecap") == "round"
            for polyline in polylines:
                scaled = (
                    list(polyline)
                    if tag == "polygon"
                    else [(x * scale, y * scale) for x, y in polyline]
                )
                if len(scaled) >= 2:
                    drawer.line(
                        scaled, fill=stroke_paint, width=line_width, joint="curve"
                    )
                if round_caps:
                    radius = stroke_width / 2
                    for point in (scaled[0], scaled[-1]):
                        drawer.ellipse(
                            [
                                point[0] - radius,
                                point[1] - radius,
                                point[0] + radius,
                                point[1] + radius,
                            ],
                            fill=stroke_paint,
                        )

        if fill != "none" and bbox is not None:
            try:
                opacity = float(attrs.get("fill-opacity", 1.0) or 1.0)
            except ValueError:
                opacity = 1.0
            _paint_shape(
                canvas,
                mask,
                fill,
                bbox,
                definitions,
                width,
                height,
                scale,
                paint,
                opacity=max(0.0, min(1.0, opacity)),
            )
    return canvas


def error(reference: Image.Image, rendered: Image.Image) -> tuple[float, float]:
    diff = ImageChops.difference(reference, rendered)
    pixels = list(diff.getdata())
    total = sum(sum(pixel) for pixel in pixels)
    mean = total / (len(pixels) * 3)
    close = sum(1 for pixel in pixels if max(pixel) <= 12) / len(pixels)
    return mean, close


def _edge_mask(image: Image.Image, threshold: int = 40) -> Image.Image:
    """Binary edge map from a luminance Sobel filter."""
    edges = image.convert("L").filter(ImageFilter.FIND_EDGES)
    return edges.point(lambda value: 255 if value > threshold else 0)


def _foreground(mask: Image.Image) -> int:
    return mask.histogram()[255]


def edge_f1(reference: Image.Image, rendered: Image.Image, tolerance: int = 2) -> float:
    """F1 overlap of edge maps, allowing a small positional tolerance.

    Precision catches edges the tracer invented; recall catches detail the
    tracer dropped. Both failure modes are common in logo tracing and neither
    shows up well in a colour-difference average.
    """
    size = 2 * tolerance + 1
    ref = _edge_mask(reference)
    out = _edge_mask(rendered)
    ref_wide = ref.filter(ImageFilter.MaxFilter(size))
    out_wide = out.filter(ImageFilter.MaxFilter(size))

    out_total = _foreground(out)
    ref_total = _foreground(ref)
    if not out_total or not ref_total:
        return 1.0 if out_total == ref_total else 0.0

    true_out = _foreground(ImageChops.darker(out, ref_wide))
    true_ref = _foreground(ImageChops.darker(ref, out_wide))
    precision = true_out / out_total
    recall = true_ref / ref_total
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def leak(reference: Image.Image, rendered: Image.Image) -> float:
    """Share of opaque source pixels that the output leaves transparent."""
    source_alpha = reference.convert("RGBA").getchannel("A")
    output_alpha = rendered.convert("RGBA").getchannel("A")
    opaque = source_alpha.point(lambda value: 255 if value >= 250 else 0)
    transparent = output_alpha.point(lambda value: 255 if value < 128 else 0)
    total = _foreground(opaque)
    if not total:
        return 0.0
    return _foreground(ImageChops.darker(opaque, transparent)) / total


def on_white(image: Image.Image) -> Image.Image:
    if image.mode != "RGBA":
        return image.convert("RGB")
    backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
    return Image.alpha_composite(backdrop, image).convert("RGB")


def main() -> int:
    import vtracer

    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    print(
        f"{'sample':<44} {'ours MAE':>8} {'vtr MAE':>8} "
        f"{'ours F1':>7} {'vtr F1':>7} {'ours leak':>9} {'vtr leak':>8}"
    )
    ours_total = vtracer_total = 0.0
    ours_f1_total = vtracer_f1_total = 0.0
    ours_leak_total = vtracer_leak_total = 0.0
    counted = 0
    for path in files:
        with Image.open(path) as image:
            image = (
                image.convert("RGBA")
                if image.mode in ("RGBA", "LA", "P")
                else image.convert("RGB")
            )
            if image.mode == "RGBA":
                # Transparent pixels carry arbitrary RGB; compare against what
                # a viewer actually shows on a white page.
                backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
                image = Image.alpha_composite(backdrop, image).convert("RGB")
            scale = min(1.0, MAX_SIDE / max(image.size))
            size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
            reference = image.resize(size, Image.LANCZOS)

        ours_svg = trace_colors(path, colors=16).svg
        vtracer.convert_file(str(path), str(ROOT / "testdata" / "comparison" / "_vtr_fid.svg"))
        vtracer_svg = (ROOT / "testdata" / "comparison" / "_vtr_fid.svg").read_text(encoding="utf-8")

        ours_rgba = rasterize(ours_svg, size[0], size[1], scale, (0, 0, 0, 0))
        theirs_rgba = rasterize(vtracer_svg, size[0], size[1], scale, (0, 0, 0, 0))
        ours = on_white(ours_rgba)
        theirs = on_white(theirs_rgba)
        ours_mae, _ours_ok = error(reference, ours)
        vtr_mae, _vtr_ok = error(reference, theirs)
        ours_f1 = edge_f1(reference, ours)
        vtr_f1 = edge_f1(reference, theirs)
        ours_leak = leak(reference, ours_rgba)
        vtr_leak = leak(reference, theirs_rgba)

        ours_total += ours_mae
        vtracer_total += vtr_mae
        ours_f1_total += ours_f1
        vtracer_f1_total += vtr_f1
        ours_leak_total += ours_leak
        vtracer_leak_total += vtr_leak
        counted += 1
        print(
            f"{path.name:<44} {ours_mae:>8.2f} {vtr_mae:>8.2f} "
            f"{ours_f1:>7.3f} {vtr_f1:>7.3f} {ours_leak:>8.2%} {vtr_leak:>8.2%}"
        )

    if counted:
        print(
            f"\nmean MAE: ours {ours_total / counted:.2f} · vtracer {vtracer_total / counted:.2f}"
        )
        print(
            f"mean Edge F1: ours {ours_f1_total / counted:.3f} · "
            f"vtracer {vtracer_f1_total / counted:.3f}"
        )
        print(
            f"mean Leak: ours {ours_leak_total / counted:.2%} · "
            f"vtracer {vtracer_leak_total / counted:.2%}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
