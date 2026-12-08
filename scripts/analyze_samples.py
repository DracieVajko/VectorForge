"""Analyse every image in testdata/samples and print a report.

Usage (from the project root):
    backend/.venv/Scripts/python scripts/analyze_samples.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engines.contour import contours_from_image  # noqa: E402
from app.formats.image import (  # noqa: E402
    dominant_colors,
    image_info,
    load_image,
    preprocess_for_tracing,
)

SAMPLES = ROOT / "testdata" / "samples"


def main() -> int:
    if not SAMPLES.exists():
        print(f"No samples directory: {SAMPLES}")
        return 1

    files = sorted(
        p
        for p in SAMPLES.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    print(f"{len(files)} samples in {SAMPLES}\n")
    failures = 0
    for path in files:
        try:
            info = image_info(path)
            with load_image(path) as image:
                colors = dominant_colors(image, 3)
                tracing = preprocess_for_tracing(image)
            palette = " | ".join(f"{hex_value} {share:.0%}" for hex_value, share in colors)
            contours = contours_from_image(path, simplify_tolerance=0.5, min_area=20.0)
            nodes = sum(len(c) for c in contours)
            print(
                f"{path.name:<45} {info.width:>4}x{info.height:<4} {info.mode:<5} "
                f"{info.format:<4} alpha={str(info.has_alpha):<5} tracing={tracing.width}x{tracing.height} "
                f"contours={len(contours)} nodes={nodes}"
            )
            print(f"    colors: {palette}")
        except Exception as exc:  # noqa: BLE001 - report every failure, keep going
            failures += 1
            print(f"{path.name:<45} FAILED: {exc}")

    print(f"\nDone: {len(files) - failures}/{len(files)} processed successfully")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
