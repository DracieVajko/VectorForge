"""Measure colour fidelity of VectorForge vs vtracer on the sample corpus.

Both SVGs are rasterized with a small even-odd path filler (no cairo needed)
at a bounded size and compared with the source image by mean absolute RGB
error. Lower is better; 0 is a perfect match.

Usage: backend/.venv/Scripts/python scripts/compare_colour_fidelity.py
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

from app.engines.color_trace import trace_colors  # noqa: E402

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

        def absolute(x: float, y: float) -> tuple[float, float]:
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


def parse_colour(value: str, gradients: dict[str, str]) -> tuple[int, int, int] | None:
    if value.startswith("url("):
        gradient_id = value[5:-1]
        return gradients.get(gradient_id)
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


def gradient_colours(root: ET.Element) -> dict[str, tuple[int, int, int]]:
    """Approximate every gradient by its middle stop colour."""
    colours: dict[str, tuple[int, int, int]] = {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in ("linearGradient", "radialGradient"):
            continue
        stops = []
        for stop in element:
            if stop.tag.rsplit("}", 1)[-1] != "stop":
                continue
            value = stop.attrib.get("stop-color", "")
            parsed = parse_colour(value, {})
            if parsed:
                stops.append(parsed)
        if stops:
            colours[element.attrib.get("id", "")] = stops[len(stops) // 2]
    return colours


def rasterize(
    svg_text: str,
    width: int,
    height: int,
    scale: float,
    background: tuple[int, ...] = (255, 255, 255),
) -> Image.Image:
    root = ET.fromstring(svg_text)
    gradients = gradient_colours(root)
    mode = "RGBA" if len(background) == 4 else "RGB"
    canvas = Image.new(mode, (width, height), background)

    def paint(colour: tuple[int, int, int]) -> tuple[int, ...]:
        return (*colour, 255) if mode == "RGBA" else colour

    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        attrs = element.attrib
        if tag == "path":
            data = attrs.get("d", "")
            colour = parse_colour(attrs.get("fill", "none"), gradients)
            polylines = flatten_path(data)
        elif tag == "polygon":
            raw = [float(v) for v in re.findall(r"-?\d*\.?\d+", attrs.get("points", ""))]
            points = [(raw[i] * scale, raw[i + 1] * scale) for i in range(0, len(raw) - 1, 2)]
            polylines = [points + ([points[0]] if points else [])]
            colour = parse_colour(attrs.get("fill", "none"), gradients)
        elif tag == "rect":
            x, y = float(attrs.get("x", 0)) * scale, float(attrs.get("y", 0)) * scale
            w, h = float(attrs.get("width", 0)) * scale, float(attrs.get("height", 0)) * scale
            colour = parse_colour(attrs.get("fill", "none"), gradients)
            if colour and w >= 1 and h >= 1:
                ImageDraw.Draw(canvas).rectangle([x, y, x + w, y + h], fill=paint(colour))
            continue
        elif tag in ("circle", "ellipse"):
            cx, cy = float(attrs.get("cx", 0)) * scale, float(attrs.get("cy", 0)) * scale
            if tag == "circle":
                rx = ry = float(attrs.get("r", 0)) * scale
            else:
                rx, ry = float(attrs.get("rx", 0)) * scale, float(attrs.get("ry", 0)) * scale
            colour = parse_colour(attrs.get("fill", "none"), gradients)
            if colour and rx > 0 and ry > 0:
                ImageDraw.Draw(canvas).ellipse(
                    [cx - rx, cy - ry, cx + rx, cy + ry], fill=paint(colour)
                )
            continue
        else:
            continue

        if colour is None or not polylines:
            continue
        mask = Image.new("1", (width, height), 0)
        for polyline in polylines:
            if len(polyline) < 3:
                continue
            # Even-odd: each subpath toggles the region under it.
            layer = Image.new("1", (width, height), 0)
            ImageDraw.Draw(layer).polygon(
                [(x * scale, y * scale) for x, y in polyline], fill=1
            )
            mask = ImageChops.logical_xor(mask, layer)
        stroke_width = float(attrs.get("stroke-width", 0) or 0) * scale
        if parse_colour(attrs.get("stroke", "none"), gradients) and stroke_width > 0:
            # A same-colour stroke overlaps the neighbouring layer and closes
            # the hairline gap between independently fitted boundaries.
            radius = max(1, round(stroke_width / 2))
            mask = (
                mask.convert("L").filter(ImageFilter.MaxFilter(2 * radius + 1)).convert("1")
            )
        canvas.paste(paint(colour), mask=mask)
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
