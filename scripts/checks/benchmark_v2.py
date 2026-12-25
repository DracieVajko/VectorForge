"""Ground-truth benchmark v2: trace known vector scenes and measure geometry.

The corpus is generated from a shape description, not from existing raster
samples, so every shape has an exact ground truth: its binary mask, topology,
colour and (for circles) centre and radius. The tracer never sees the source
SVG, only the antialiased PNG rendered from it.

Scenes marked ``gate`` must meet the aggregate thresholds; ``tracked`` scenes
are measured and reported but do not fail the run while the corresponding
feature (overlap blending, centerline, OCR, gradients) is still in progress.

Usage: backend/.venv/Scripts/python scripts/checks/benchmark_v2.py [--keep]
Writes artifacts/benchmark_v2.json and per-scene PNG/SVG files.
"""

from __future__ import annotations

import json
import math
import re
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from defusedxml import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from app.benchmark.metrics import (
    boundary_pixels,
    character_error_rate,
    components,
    delta_e_2000,
    holes,
    kasa_circle,
    word_error_rate,
)
from app.engines.color_trace import ColorTraceOptions, trace_colors
from compare_colour_fidelity import edge_f1, rasterize

SIZE = 1024
SUPERSAMPLE = 4
OUT = ROOT / "artifacts" / "benchmark_v2"
JSON_OUT = ROOT / "artifacts" / "benchmark_v2.json"
WHITE = (255, 255, 255)
COMMAND = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]")


def atomic_write(target: Path, payload: bytes) -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(payload)
    temp.replace(target)

THRESHOLDS = {
    "mean_iou": 0.90,
    "mean_mae": 8.0,
    "mean_edge_f1": 0.90,
    "topology_match": 0.75,
    "circle_error_px": 4.0,
    "symmetry_error": 0.02,
}


@dataclass(frozen=True)
class Shape:
    kind: str  # circle, rect, polygon
    colour: tuple[int, int, int]
    params: dict[str, object]
    label: str = ""


@dataclass(frozen=True)
class GradientShape:
    kind: str  # circle, rect
    params: dict[str, object]
    start: tuple[int, int, int]
    end: tuple[int, int, int]
    direction: str = "horizontal"  # horizontal, vertical


@dataclass(frozen=True)
class Scene:
    name: str
    shapes: tuple[Shape, ...]
    gate: bool = True
    gradient: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None
    gradient_box: tuple[int, int, int, int] | None = None
    gradient_shapes: tuple[GradientShape, ...] = ()
    blend_circle: tuple[Shape, float] | None = None
    text: str | None = None
    symmetric: bool = False
    options: dict[str, object] = field(default_factory=dict)


def star(
    cx: float,
    cy: float,
    outer: float,
    inner: float,
    points: int = 5,
    colour: tuple[int, int, int] = (194, 24, 91),
) -> Shape:
    coordinates: list[tuple[float, float]] = []
    for index in range(points * 2):
        radius = outer if index % 2 == 0 else inner
        angle = -math.pi / 2 + index * math.pi / points
        coordinates.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return Shape("polygon", colour, {"points": coordinates}, "star")


def thick_line(
    x0: float, y0: float, x1: float, y1: float, width: float
) -> Shape:
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    points = [
        (x0 + nx, y0 + ny),
        (x1 + nx, y1 + ny),
        (x1 - nx, y1 - ny),
        (x0 - nx, y0 - ny),
    ]
    return Shape("polygon", (20, 20, 20), {"points": points}, "stroke")


SCENES: tuple[Scene, ...] = (
    Scene(
        "geometry",
        (
            Shape("circle", (217, 43, 43), {"cx": 300, "cy": 300, "r": 140}, "red circle"),
            Shape("rect", (31, 111, 235), {"x": 660, "y": 170, "w": 240, "h": 200}, "blue rect"),
            Shape(
                "polygon",
                (26, 156, 74),
                {"points": [(250, 820), (470, 820), (360, 600)]},
                "green triangle",
            ),
            Shape("circle", (242, 183, 5), {"cx": 760, "cy": 760, "r": 90}, "yellow circle"),
        ),
    ),
    Scene(
        "rings",
        (
            Shape("circle", (43, 76, 155), {"cx": 512, "cy": 512, "r": 270}, "outer ring"),
            Shape("circle", WHITE, {"cx": 512, "cy": 512, "r": 170}, "white counter"),
            Shape("circle", (43, 76, 155), {"cx": 512, "cy": 512, "r": 70}, "centre dot"),
        ),
    ),
    Scene(
        "symmetry",
        (
            Shape("circle", (123, 63, 242), {"cx": 300, "cy": 512, "r": 120}, "left circle"),
            Shape("circle", (123, 63, 242), {"cx": 724, "cy": 512, "r": 120}, "right circle"),
            Shape(
                "polygon",
                (224, 123, 0),
                {"points": [(512, 400), (592, 512), (512, 624), (432, 512)]},
                "diamond",
            ),
        ),
        symmetric=True,
    ),
    Scene(
        "asymmetry",
        (
            Shape("circle", (123, 63, 242), {"cx": 330, "cy": 430, "r": 120}, "left circle"),
            Shape("rect", (15, 155, 142), {"x": 650, "y": 650, "w": 180, "h": 140}, "right rect"),
        ),
    ),
    Scene(
        "star",
        (
            star(512, 500, 260, 110),
            Shape("circle", (242, 183, 5), {"cx": 820, "cy": 820, "r": 80}, "yellow circle"),
        ),
    ),
    Scene(
        "logo",
        (
            Shape("circle", (31, 111, 235), {"cx": 400, "cy": 400, "r": 180}, "outer ring"),
            Shape("circle", WHITE, {"cx": 400, "cy": 400, "r": 110}, "white counter"),
            star(720, 360, 150, 64, colour=(224, 123, 0)),
            Shape("rect", (26, 156, 74), {"x": 650, "y": 650, "w": 180, "h": 120}, "green box"),
            Shape("circle", (194, 24, 91), {"cx": 350, "cy": 760, "r": 80}, "magenta circle"),
        ),
    ),
    Scene(
        "overlap",
        (
            Shape("circle", (217, 43, 43), {"cx": 430, "cy": 520, "r": 180}, "red circle"),
            Shape("circle", (31, 111, 235), {"cx": 594, "cy": 520, "r": 180}, "blue circle"),
        ),
        gate=False,
    ),
    Scene(
        "overlap_blend",
        (
            Shape("circle", (220, 30, 40), {"cx": 400, "cy": 512, "r": 180}, "red circle"),
        ),
        gate=False,
        blend_circle=(
            Shape("circle", (30, 60, 220), {"cx": 520, "cy": 512, "r": 180}, "blue circle"),
            0.5,
        ),
    ),
    Scene(
        "thin_strokes",
        (
            thick_line(200, 512, 824, 512, 6),
            thick_line(512, 200, 512, 824, 6),
            thick_line(250, 760, 774, 260, 6),
        ),
        gate=False,
        options={"centerline": True},
    ),
    Scene("text", (), gate=False, text="VECTOR"),
    Scene(
        "gradient",
        (),
        gate=False,
        gradient=((217, 43, 43), (31, 111, 235)),
        gradient_box=(120, 300, 904, 724),
    ),
    Scene(
        "gradient_regions",
        (),
        gate=False,
        gradient_shapes=(
            GradientShape(
                "circle",
                {"cx": 280, "cy": 260, "r": 180},
                (220, 30, 40),
                (30, 60, 220),
                "horizontal",
            ),
            GradientShape(
                "rect",
                {"x": 430, "y": 430, "w": 280, "h": 260},
                (20, 160, 70),
                (245, 210, 20),
                "vertical",
            ),
        ),
    ),
)


def _scaled(value: float, scale: int) -> float:
    return value * scale


def draw_shape(draw: ImageDraw.ImageDraw, shape: Shape, scale: int) -> None:
    params = shape.params
    if shape.kind == "circle":
        cx = _scaled(float(params["cx"]), scale)
        cy = _scaled(float(params["cy"]), scale)
        radius = _scaled(float(params["r"]), scale)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=shape.colour)
    elif shape.kind == "rect":
        x = _scaled(float(params["x"]), scale)
        y = _scaled(float(params["y"]), scale)
        w = _scaled(float(params["w"]), scale)
        h = _scaled(float(params["h"]), scale)
        draw.rectangle([x, y, x + w, y + h], fill=shape.colour)
    elif shape.kind == "polygon":
        points = [
            (_scaled(float(x), scale), _scaled(float(y), scale))
            for x, y in params["points"]  # type: ignore[union-attr]
        ]
        draw.polygon(points, fill=shape.colour)
    else:
        raise ValueError(f"unknown shape kind {shape.kind!r}")


def _gradient_image(
    width: int,
    height: int,
    start: tuple[int, int, int],
    end: tuple[int, int, int],
    direction: str,
) -> Image.Image:
    mask = Image.linear_gradient("L")
    if direction == "horizontal":
        mask = mask.rotate(90, expand=True)
    mask = mask.resize((width, height), Image.Resampling.BILINEAR)
    first = Image.new("RGB", (width, height), start)
    second = Image.new("RGB", (width, height), end)
    return Image.composite(second, first, mask)


def render_source(scene: Scene, size: int = SIZE) -> Image.Image:
    scale = SUPERSAMPLE
    canvas = Image.new("RGB", (size * scale, size * scale), WHITE)
    if scene.gradient and scene.gradient_box:
        start, end = scene.gradient
        x0, y0, x1, y1 = scene.gradient_box
        width, height = (x1 - x0) * scale, (y1 - y0) * scale
        canvas.paste(
            _gradient_image(width, height, start, end, "horizontal"),
            (x0 * scale, y0 * scale),
        )
    for gradient_shape in scene.gradient_shapes:
        params = gradient_shape.params
        if gradient_shape.kind == "circle":
            cx, cy, radius = float(params["cx"]), float(params["cy"]), float(params["r"])
            x, y = int((cx - radius) * scale), int((cy - radius) * scale)
            width = height = int(radius * 2 * scale)
            gradient = _gradient_image(
                width, height, gradient_shape.start, gradient_shape.end, gradient_shape.direction
            )
            mask = Image.new("L", (width, height), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, width - 1, height - 1], fill=255)
            canvas.paste(gradient, (x, y), mask)
        elif gradient_shape.kind == "rect":
            x, y = int(float(params["x"]) * scale), int(float(params["y"]) * scale)
            width = int(float(params["w"]) * scale)
            height = int(float(params["h"]) * scale)
            canvas.paste(
                _gradient_image(
                    width, height, gradient_shape.start, gradient_shape.end, gradient_shape.direction
                ),
                (x, y),
            )
    draw = ImageDraw.Draw(canvas)
    for shape in scene.shapes:
        draw_shape(draw, shape, scale)
    if scene.blend_circle:
        shape, alpha = scene.blend_circle
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        blended = replace(
            shape, colour=(*shape.colour, round(alpha * 255))  # type: ignore[arg-type]
        )
        draw_shape(ImageDraw.Draw(layer), blended, scale)
        canvas = Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB")
    if scene.text:
        font = _font(120 * scale)
        box = draw.textbbox((0, 0), scene.text, font=font)
        x = (size * scale - (box[2] - box[0])) / 2 - box[0]
        y = (size * scale - (box[3] - box[1])) / 2 - box[1]
        draw.text((x, y), scene.text, font=font, fill=(20, 20, 20))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _try_truetype(name: str, size: int):
    from PIL import ImageFont

    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return None


def _font(size: int):
    from PIL import ImageFont

    for name in ("arialbd.ttf", "arial.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        font = _try_truetype(name, size)
        if font is not None:
            return font
    return ImageFont.load_default(size=size)


def render_label_map(scene: Scene, palette: list[tuple[int, int, int]], size: int = SIZE) -> Image.Image:
    """Per-pixel palette index after z-order compositing (white = 0)."""
    labels = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(labels)
    for shape in scene.shapes:
        index = palette.index(shape.colour)
        if shape.kind == "circle":
            params = shape.params
            cx, cy, radius = float(params["cx"]), float(params["cy"]), float(params["r"])
            draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=index)
        elif shape.kind == "rect":
            params = shape.params
            x, y = float(params["x"]), float(params["y"])
            draw.rectangle([x, y, x + float(params["w"]), y + float(params["h"])], fill=index)
        elif shape.kind == "polygon":
            points = [(float(x), float(y)) for x, y in shape.params["points"]]  # type: ignore[union-attr]
            draw.polygon(points, fill=index)
    return labels


def source_svg(scene: Scene, size: int = SIZE) -> str:
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 {size} {size}">'
        )
    ]
    if scene.gradient and scene.gradient_box:
        start, end = scene.gradient
        x0, y0, x1, y1 = scene.gradient_box
        parts.append(
            '<defs><linearGradient id="bench" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="#{start[0]:02x}{start[1]:02x}{start[2]:02x}"/>'
            f'<stop offset="1" stop-color="#{end[0]:02x}{end[1]:02x}{end[2]:02x}"/>'
            "</linearGradient></defs>"
        )
        parts.append(
            f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="url(#bench)"/>'
        )
    gradient_defs: list[str] = []
    for index, gradient_shape in enumerate(scene.gradient_shapes):
        start, end = gradient_shape.start, gradient_shape.end
        if gradient_shape.direction == "horizontal":
            start_xy, end_xy = (0, 0), (1, 0)
        else:
            start_xy, end_xy = (0, 0), (0, 1)
        gradient_defs.append(
            f'<linearGradient id="bench-g{index}" x1="{start_xy[0]}" y1="{start_xy[1]}" '
            f'x2="{end_xy[0]}" y2="{end_xy[1]}">'
            f'<stop offset="0" stop-color="#{start[0]:02x}{start[1]:02x}{start[2]:02x}"/>'
            f'<stop offset="1" stop-color="#{end[0]:02x}{end[1]:02x}{end[2]:02x}"/>'
            "</linearGradient>"
        )
    if gradient_defs:
        parts.append("<defs>" + "".join(gradient_defs) + "</defs>")
    for index, gradient_shape in enumerate(scene.gradient_shapes):
        params = gradient_shape.params
        fill = f"url(#bench-g{index})"
        if gradient_shape.kind == "circle":
            parts.append(
                f'<circle cx="{params["cx"]}" cy="{params["cy"]}" r="{params["r"]}" fill="{fill}"/>'
            )
        elif gradient_shape.kind == "rect":
            parts.append(
                f'<rect x="{params["x"]}" y="{params["y"]}" width="{params["w"]}" '
                f'height="{params["h"]}" fill="{fill}"/>'
            )
    for shape in scene.shapes:
        colour = f"#{shape.colour[0]:02x}{shape.colour[1]:02x}{shape.colour[2]:02x}"
        params = shape.params
        if shape.kind == "circle":
            parts.append(
                f'<circle cx="{params["cx"]}" cy="{params["cy"]}" r="{params["r"]}" fill="{colour}"/>'
            )
        elif shape.kind == "rect":
            parts.append(
                f'<rect x="{params["x"]}" y="{params["y"]}" width="{params["w"]}" '
                f'height="{params["h"]}" fill="{colour}"/>'
            )
        elif shape.kind == "polygon":
            points = " ".join(f"{x},{y}" for x, y in params["points"])  # type: ignore[union-attr]
            parts.append(f'<polygon points="{points}" fill="{colour}"/>')
    if scene.blend_circle:
        shape, alpha = scene.blend_circle
        colour = f"#{shape.colour[0]:02x}{shape.colour[1]:02x}{shape.colour[2]:02x}"
        params = shape.params
        if shape.kind == "circle":
            parts.append(
                f'<circle cx="{params["cx"]}" cy="{params["cy"]}" r="{params["r"]}" '
                f'fill="{colour}" fill-opacity="{alpha}"/>'
            )
        elif shape.kind == "rect":
            parts.append(
                f'<rect x="{params["x"]}" y="{params["y"]}" width="{params["w"]}" '
                f'height="{params["h"]}" fill="{colour}" fill-opacity="{alpha}"/>'
            )
    if scene.text:
        parts.append(
            f'<text x="{size / 2}" y="{size / 2 + 42}" font-family="Arial" font-size="120" '
            f'font-weight="bold" text-anchor="middle" fill="#141414">{scene.text}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def palette_for(scene: Scene) -> list[tuple[int, int, int]]:
    palette = [WHITE]
    for shape in scene.shapes:
        if shape.colour not in palette:
            palette.append(shape.colour)
    return palette


def _mask_bytes(image: Image.Image) -> bytes:
    return image.convert("L").tobytes()


def _palette_mask(quantized: Image.Image, index: int) -> Image.Image:
    """Mask of pixels whose palette index equals ``index``.

    ``point`` on a P image maps indices, but converting the result straight to
    mode 1 would interpret the palette luminance. Rebuilding an L image from
    the raw index bytes keeps 255 = selected.
    """
    raw = quantized.point(lambda value, i=index: 255 if value == i else 0).tobytes()
    return Image.frombytes("L", quantized.size, raw).convert("1")


def _balanced_io(left: Image.Image, right: Image.Image) -> float:
    intersection = ImageChops.logical_and(left, right).histogram()[255]
    union = ImageChops.logical_or(left, right).histogram()[255]
    return intersection / union if union else 1.0


def _topology(mask: Image.Image) -> tuple[int, int]:
    raw = _mask_bytes(mask)
    return components(raw, SIZE, SIZE), holes(raw, SIZE, SIZE)


def _eroded_mean(image: Image.Image, mask: Image.Image) -> tuple[float, float, float]:
    eroded = mask.convert("L").filter(ImageFilter.MinFilter(9))
    if eroded.getbbox() is None:
        eroded = mask.convert("L")
    means = ImageStat.Stat(image, mask=eroded).mean
    return means[0], means[1], means[2]


def _circle_error(
    mask: Image.Image, shape: Shape
) -> tuple[float, float] | None:
    box = mask.getbbox()
    if box is None:
        return None
    cropped = mask.crop(box)
    width, height = cropped.size
    points = boundary_pixels(_mask_bytes(cropped), width, height)
    if len(points) < 3:
        return None
    absolute = [(x + box[0], y + box[1]) for x, y in points]
    try:
        center_x, center_y, radius = kasa_circle(absolute)
    except ValueError:
        return None
    params = shape.params
    return (
        math.hypot(center_x - float(params["cx"]), center_y - float(params["cy"])),
        abs(radius - float(params["r"])),
    )


def _node_count(svg: str) -> tuple[int, int]:
    root = ET.fromstring(svg)
    paths = 0
    commands = 0
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "path":
            continue
        paths += 1
        commands += len(COMMAND.findall(element.attrib.get("d", "")))
    return paths, commands


def _ocr_text(png: Path) -> str | None:
    try:
        from app.engines.ocr import TesseractOcr

        engine = TesseractOcr()
        if not engine.is_available():
            return None
        regions = engine.recognize(png)
    except Exception:  # noqa: BLE001 - OCR is optional in the benchmark
        return None
    ordered = sorted(regions, key=lambda region: (region.y // 20, region.x))
    return " ".join(region.text for region in ordered if region.text).strip()


def evaluate(scene: Scene) -> dict[str, object]:
    OUT.mkdir(parents=True, exist_ok=True)
    png_path = OUT / f"{scene.name}.png"
    svg_path = OUT / f"{scene.name}-source.svg"
    source = render_source(scene)
    source.save(png_path)
    atomic_write(svg_path, source_svg(scene).encode("utf-8"))

    started = time.perf_counter()
    result = trace_colors(png_path, ColorTraceOptions(colors=16, max_side=SIZE, **scene.options))
    elapsed = time.perf_counter() - started
    traced_path = OUT / f"{scene.name}-traced.svg"
    atomic_write(traced_path, result.svg.encode("utf-8"))

    width, height = result.width, result.height
    rendered = rasterize(result.svg, width, height, 1.0)
    difference = ImageChops.difference(source, rendered)
    mae = sum(ImageStat.Stat(difference).mean) / 3
    f1 = edge_f1(source, rendered)
    white = Image.new("RGB", source.size, WHITE)
    source_foreground = (
        ImageChops.difference(source, white).convert("L").point(lambda value: 255 if value > 8 else 0)
    )
    rendered_background = (
        ImageChops.difference(rendered, white)
        .convert("L")
        .point(lambda value: 255 if value <= 8 else 0)
    )
    foreground = source_foreground.histogram()[255]
    leak = (
        ImageChops.logical_and(
            source_foreground.convert("1", dither=Image.Dither.NONE),
            rendered_background.convert("1", dither=Image.Dither.NONE),
        ).histogram()[255]
        / foreground
        if foreground
        else 0.0
    )

    palette = palette_for(scene)
    palette_image = Image.new("P", (1, 1))
    flat = [channel for colour in palette for channel in colour]
    flat.extend([0, 0, 0] * (256 - len(palette)))
    palette_image.putpalette(flat)
    quantized = rendered.convert("RGB").quantize(
        palette=palette_image, dither=Image.Dither.NONE
    )

    groups: list[dict[str, object]] = []
    ious: list[float] = []
    topology_matches = 0
    topology_total = 0
    colour_errors: list[float] = []
    circle_errors: list[tuple[float, float]] = []
    labels = render_label_map(scene, palette)

    for index, colour in enumerate(palette[1:], start=1):
        source_mask = labels.point(lambda value, i=index: 255 if value == i else 0).convert("1")
        output_mask = _palette_mask(quantized, index)
        score = _balanced_io(source_mask, output_mask)
        ious.append(score)
        source_topology = _topology(source_mask)
        output_topology = _topology(output_mask)
        topology_total += 1
        if source_topology == output_topology:
            topology_matches += 1
        mean = _eroded_mean(rendered, source_mask)
        error = delta_e_2000(colour, tuple(round(channel) for channel in mean))
        colour_errors.append(error)

        circles = [
            shape
            for shape in scene.shapes
            if shape.colour == colour and shape.kind == "circle"
        ]
        expected_area = math.pi * float(circles[0].params["r"]) ** 2 if len(circles) == 1 else 0.0
        actual_area = source_mask.histogram()[255]
        complete_disc = expected_area and abs(actual_area - expected_area) / expected_area < 0.03
        if len(circles) == 1 and complete_disc and source_topology == (1, 0):
            measured = _circle_error(output_mask, circles[0])
            if measured:
                circle_errors.append(measured)

        groups.append(
            {
                "colour": f"#{colour[0]:02x}{colour[1]:02x}{colour[2]:02x}",
                "iou": round(score, 4),
                "source_topology": source_topology,
                "output_topology": output_topology,
                "delta_e": round(error, 2),
            }
        )

    paths, commands = _node_count(result.svg)
    metrics: dict[str, object] = {
        "name": scene.name,
        "gate": scene.gate,
        "mae": round(mae, 3),
        "edge_f1": round(f1, 4),
        "leak": round(leak, 4),
        "mean_iou": round(sum(ious) / len(ious), 4) if ious else None,
        "topology_match": topology_matches == topology_total,
        "topology_pairs": [topology_matches, topology_total],
        "max_delta_e": round(max(colour_errors), 2) if colour_errors else None,
        "circle_errors": [
            {"centre_px": round(centre, 2), "radius_px": round(radius, 2)}
            for centre, radius in circle_errors
        ],
        "paths": paths,
        "commands": commands,
        "seconds": round(elapsed, 2),
        "groups": groups,
    }

    if scene.symmetric:
        union_mask = Image.new("1", (width, height), 0)
        for index in range(1, len(palette)):
            union_mask = ImageChops.logical_or(union_mask, _palette_mask(quantized, index))
        flipped = union_mask.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        shape_error = ImageChops.logical_xor(union_mask, flipped).histogram()[255]
        foreground = union_mask.histogram()[255]
        colour_difference = ImageChops.difference(
            rendered, rendered.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        )
        colour_mean = sum(ImageStat.Stat(colour_difference, mask=union_mask).mean) / 3 / 255
        metrics["symmetry_shape_error"] = round(shape_error / foreground if foreground else 0.0, 5)
        metrics["symmetry_colour_error"] = round(colour_mean, 5)

    if scene.text:
        recognized = _ocr_text(png_path)
        metrics["ocr_text"] = recognized
        if recognized is not None:
            reference = scene.text.upper()
            hypothesis = re.sub(r"[^A-Z0-9 ]", "", recognized.upper()).strip()
            metrics["text_cer"] = round(character_error_rate(reference, hypothesis), 4)
            metrics["text_wer"] = round(word_error_rate(reference, hypothesis), 4)

    return metrics


def main() -> int:
    keep = "--keep" in sys.argv
    rendered: list[dict[str, object]] = []
    for scene in SCENES:
        try:
            metrics = evaluate(scene)
        except Exception as error:  # noqa: BLE001 - report the scene, keep the run going
            metrics = {"name": scene.name, "gate": scene.gate, "error": repr(error)}
        rendered.append(metrics)

    print(
        f"{'scene':<16} {'MAE':>6} {'F1':>6} {'IoU':>6} {'topo':>5} "
        f"{'circ':>7} {'nodes':>7} {'paths':>5} {'time':>6}"
    )
    for metrics in rendered:
        name = str(metrics["name"]) + ("*" if not metrics["gate"] else "")
        if "error" in metrics:
            print(f"{name:<16} ERROR {metrics['error']}")
            continue
        circle = "-"
        if metrics["circle_errors"]:
            worst = max(
                max(item["centre_px"], item["radius_px"])
                for item in metrics["circle_errors"]
            )
            circle = f"{worst:.1f}"
        topology = (
            f"{metrics['topology_pairs'][0]}/{metrics['topology_pairs'][1]}"
            if metrics["topology_pairs"][1]
            else "-"
        )
        print(
            f"{name:<16} {metrics['mae']:>6.2f} {metrics['edge_f1']:>6.3f} "
            f"{(metrics['mean_iou'] if metrics['mean_iou'] is not None else 0):>6.3f} "
            f"{topology:>5} {circle:>7} {metrics['commands']:>7} "
            f"{metrics['paths']:>5} {metrics['seconds']:>5.1f}s"
        )

    gate_all = [metrics for metrics in rendered if metrics["gate"]]
    failures: list[str] = []
    errored = [metrics for metrics in gate_all if "error" in metrics]
    if errored:
        failures.append(
            "gate scene errors: " + ", ".join(str(metrics["name"]) for metrics in errored)
        )
    gate = [metrics for metrics in gate_all if "error" not in metrics]
    summary: dict[str, object] = {}
    if gate:
        mean_mae = sum(float(metrics["mae"]) for metrics in gate) / len(gate)
        mean_f1 = sum(float(metrics["edge_f1"]) for metrics in gate) / len(gate)
        mean_iou = sum(float(metrics["mean_iou"]) for metrics in gate) / len(gate)
        topology_pairs = [sum(int(m["topology_pairs"][0]) for m in gate), sum(int(m["topology_pairs"][1]) for m in gate)]
        topology_ratio = topology_pairs[0] / topology_pairs[1] if topology_pairs[1] else 1.0
        symmetry_errors = [
            float(metrics["symmetry_shape_error"])
            for metrics in gate
            if "symmetry_shape_error" in metrics
        ]
        circle_worst = max(
            (
                max(max(item["centre_px"], item["radius_px"]) for item in metrics["circle_errors"])
                for metrics in gate
                if metrics["circle_errors"]
            ),
            default=0.0,
        )
        summary = {
            "mean_mae": round(mean_mae, 3),
            "mean_edge_f1": round(mean_f1, 4),
            "mean_iou": round(mean_iou, 4),
            "topology_match_ratio": round(topology_ratio, 4),
            "worst_circle_error_px": round(circle_worst, 2),
            "worst_symmetry_error": round(max(symmetry_errors, default=0.0), 5),
        }
        if mean_iou < THRESHOLDS["mean_iou"]:
            failures.append(f"mean IoU {mean_iou:.3f} < {THRESHOLDS['mean_iou']}")
        if mean_mae > THRESHOLDS["mean_mae"]:
            failures.append(f"mean MAE {mean_mae:.3f} > {THRESHOLDS['mean_mae']}")
        if mean_f1 < THRESHOLDS["mean_edge_f1"]:
            failures.append(f"mean Edge F1 {mean_f1:.3f} < {THRESHOLDS['mean_edge_f1']}")
        if topology_ratio < THRESHOLDS["topology_match"]:
            failures.append(f"topology {topology_ratio:.3f} < {THRESHOLDS['topology_match']}")
        if circle_worst > THRESHOLDS["circle_error_px"]:
            failures.append(f"circle error {circle_worst:.2f}px > {THRESHOLDS['circle_error_px']}")
        if max(symmetry_errors, default=0.0) > THRESHOLDS["symmetry_error"]:
            failures.append("symmetry error above threshold")
        print()
        print(
            f"gate mean: IoU {mean_iou:.3f}, MAE {mean_mae:.2f}, F1 {mean_f1:.3f}, "
            f"topology {topology_ratio:.2f}"
        )

    payload = {
        "version": 2,
        "size": SIZE,
        "thresholds": THRESHOLDS,
        "summary": summary,
        "scenes": rendered,
    }
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(JSON_OUT, json.dumps(payload, indent=2).encode("utf-8"))

    if not keep:
        for path in OUT.glob("*.png"):
            path.unlink(missing_ok=True)
        for path in OUT.glob("*-traced.svg"):
            path.unlink(missing_ok=True)

    if failures:
        print("FAIL: " + "; ".join(failures))
        return 1
    print(f"VERDICT: gate scenes met all thresholds ({len(gate)} scenes, {len(rendered) - len(gate)} tracked)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
