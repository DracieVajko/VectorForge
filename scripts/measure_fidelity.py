"""Rasterize the reconstructed SVG and measure fidelity against the source.

cairo is not available in this environment, so this uses a small flattening
rasterizer: every cubic/quadratic is subdivided into a polyline and drawn with
Pillow at the size of the source mask. It then reports IoU between the
reconstructed ink and the source ink, which is an honest quality number.

Usage: backend/.venv/Scripts/python scripts/measure_fidelity.py
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from PIL import Image, ImageDraw  # noqa: E402

from app.engines.contour import binary_mask  # noqa: E402
from app.formats.image import load_image, preprocess_for_tracing  # noqa: E402

SAMPLES = ROOT / "testdata" / "samples"
EXPORTS = ROOT / "testdata" / "exports"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
STEPS = 12
TOKEN = re.compile(r"[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")


def flatten_path(data: str) -> list[list[tuple[float, float]]]:
    """Flatten SVG path data into polylines (absolute M/L/C/Q/Z only)."""
    tokens = TOKEN.findall(data)
    polylines: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    cursor = (0.0, 0.0)
    start = (0.0, 0.0)
    command = ""
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token.upper()
            index += 1
            if command == "Z":
                if current:
                    current.append(start)
                    polylines.append(current)
                    current = []
                cursor = start
            continue

        def numbers(count: int) -> list[float]:
            nonlocal index
            values = [float(tokens[index + i]) for i in range(count)]
            index += count
            return values

        if command == "M":
            x, y = numbers(2)
            if current:
                polylines.append(current)
            cursor = start = (x, y)
            current = [(x, y)]
        elif command == "L":
            x, y = numbers(2)
            current.append((x, y))
            cursor = (x, y)
        elif command == "C":
            x1, y1, x2, y2, x, y = numbers(6)
            x0, y0 = cursor
            for step in range(1, STEPS + 1):
                t = step / STEPS
                u = 1 - t
                px = u**3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * x
                py = u**3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * y
                current.append((px, py))
            cursor = (x, y)
        elif command == "Q":
            x1, y1, x, y = numbers(4)
            x0, y0 = cursor
            for step in range(1, STEPS + 1):
                t = step / STEPS
                u = 1 - t
                px = u * u * x0 + 2 * u * t * x1 + t * t * x
                py = u * u * y0 + 2 * u * t * y1 + t * t * y
                current.append((px, py))
            cursor = (x, y)
        else:
            index += 1

    if current:
        polylines.append(current)
    return polylines


def rasterize(svg_text: str, width: int, height: int, fill_shapes: bool = False) -> Image.Image:
    """Render all SVG element types.

    With ``fill_shapes`` the closed shapes are filled using the even-odd rule
    (nested rings become holes, exactly how editors interpret a compound
    path), then outlines are stroked on top.
    """
    from PIL import ImageChops

    outline = Image.new("L", (width, height), 255)
    stroke = ImageDraw.Draw(outline)
    filled = [Image.new("1", (width, height), 0)]  # even-odd accumulator
    root = ET.fromstring(svg_text)

    def num(attrs, key: str, default: float = 0.0) -> float:
        try:
            return float(attrs.get(key, default))
        except (TypeError, ValueError):
            return default

    def xor_layer(painter) -> None:
        """XOR a freshly painted shape into the fill accumulator."""
        layer = Image.new("1", (width, height), 0)
        painter(ImageDraw.Draw(layer))
        filled[0] = ImageChops.logical_xor(filled[0], layer)

    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        attrs = element.attrib

        if tag == "path":
            data = attrs.get("d", "")
            closed = data.strip().upper().endswith("Z")
            for polyline in flatten_path(data):
                if len(polyline) < 2:
                    continue
                if fill_shapes and closed and len(polyline) >= 3:
                    xor_layer(lambda d, p=polyline: d.polygon(p, fill=1))
                stroke.line(polyline, fill=0, width=2, joint="curve")

        elif tag in ("polygon", "polyline"):
            raw = [float(v) for v in TOKEN.findall(attrs.get("points", ""))]
            points = list(zip(raw[0::2], raw[1::2], strict=False))
            if len(points) < 2:
                continue
            if fill_shapes and tag == "polygon" and len(points) >= 3:
                xor_layer(lambda d, p=points: d.polygon(p, fill=1))
            path = points + ([points[0]] if tag == "polygon" else [])
            stroke.line(path, fill=0, width=2, joint="curve")

        elif tag in ("circle", "ellipse"):
            if tag == "circle":
                cx, cy = num(attrs, "cx"), num(attrs, "cy")
                rx = ry = num(attrs, "r")
            else:
                cx, cy = num(attrs, "cx"), num(attrs, "cy")
                rx, ry = num(attrs, "rx"), num(attrs, "ry")
            box = [cx - rx, cy - ry, cx + rx, cy + ry]
            if fill_shapes:
                xor_layer(lambda d, b=box: d.ellipse(b, fill=1))
            stroke.ellipse(box, outline=0, width=2)

        elif tag == "rect":
            x, y = num(attrs, "x"), num(attrs, "y")
            w, h = num(attrs, "width"), num(attrs, "height")
            box = [x, y, x + w, y + h]
            if fill_shapes:
                xor_layer(lambda d, b=box: d.rectangle(b, fill=1))
            stroke.rectangle(box, outline=0, width=2)

    if fill_shapes:
        outline.paste(0, mask=filled[0])  # fill area behind the strokes
    return outline



def iou(a: Image.Image, b: Image.Image, threshold: int = 128) -> float:
    pa = a.tobytes()
    pb = b.tobytes()
    inter = union = 0
    for va, vb in zip(pa, pb, strict=False):
        ia, ib = va < threshold, vb < threshold
        if ia and ib:
            inter += 1
        if ia or ib:
            union += 1
    return inter / union if union else 1.0


def main() -> int:
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No samples in {SAMPLES}")
        return 1

    print(f"Fidelity of reconstructed SVG vs source mask ({len(files)} samples)\n")
    scores: list[float] = []
    for path in files:
        svg_path = EXPORTS / f"{path.stem}.svg"
        if not svg_path.exists():
            print(f"SKIP {path.name:<45} no exported SVG")
            continue
        with load_image(path) as image:
            # Full resolution on both sides: the exported SVG is in the
            # original coordinate space, so the mask must be too.
            processed = preprocess_for_tracing(image, max_side=max(image.size))
            source_mask = binary_mask(processed, threshold=128)
        width, height = processed.size

        source = Image.new("L", (width, height), 255)
        pixels = source.load()
        for y, row in enumerate(source_mask):
            for x, ink in enumerate(row):
                if ink:
                    pixels[x, y] = 0

        rendered = rasterize(svg_path.read_text(encoding="utf-8"), width, height, fill_shapes=True)
        score = iou(source, rendered)
        scores.append(score)
        bar = "#" * int(score * 30)
        print(f"{path.stem:<44} IoU={score:6.3f} |{bar:<30}|")

    if scores:
        print(f"\nmean IoU = {sum(scores) / len(scores):.3f} over {len(scores)} samples")
        print("(1.000 = perfect overlap; line-art reconstructions typically land 0.3-0.7)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
