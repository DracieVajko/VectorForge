"""Quality check on the reconstructed SVG: detect geometry outside the canvas.

A reconstruction is wrong if any coordinate falls far outside the source
image bounds - that indicates a runaway control point rather than a real
shape. Prints per-sample statistics.

Usage: backend/.venv/Scripts/python scripts/check_svg_quality.py
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECONSTRUCTED = ROOT / "testdata" / "reconstructed"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def coordinates(svg: str) -> list[float]:
    values: list[float] = []
    for element in ET.fromstring(svg).iter():
        name = element.tag.rsplit("}", 1)[-1]
        for attribute in ("cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2", "d", "points"):
            raw = element.attrib.get(attribute)
            if raw:
                values.extend(float(v) for v in NUMBER.findall(raw))
    return values


def main() -> int:
    files = sorted(RECONSTRUCTED.glob("*.svg"))
    if not files:
        print(f"No reconstructed SVG in {RECONSTRUCTED}")
        return 1

    failures = 0
    print(f"{len(files)} reconstructed files\n")
    for path in files:
        text = path.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        view_box = root.attrib.get("viewBox", "0 0 0 0").split()
        width, height = float(view_box[2]), float(view_box[3])
        values = coordinates(text)
        if not values:
            print(f"{path.name:<45} EMPTY")
            failures += 1
            continue

        limit = max(width, height) * 1.5
        outliers = [v for v in values if v < -limit or v > limit]
        worst = max(values)
        status = "OK  " if not outliers else "FAIL"
        if outliers:
            failures += 1
        print(
            f"{status} {path.name:<45} canvas={width:.0f}x{height:.0f} "
            f"max_coord={worst:>9.1f} limit={limit:>7.0f} outliers={len(outliers)}"
        )

    print(f"\n{len(files) - failures}/{len(files)} within canvas bounds")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
