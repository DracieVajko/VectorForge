"""Run the full reconstruction pipeline on every sample image.

image -> mask -> contours -> Rust geometry core -> reconstructed SVG summary

Usage (from the project root, after `cargo build -p vectorforge-cli`):
    backend/.venv/Scripts/python scripts/reconstruct_samples.py
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engines.contour import contours_from_image  # noqa: E402
from app.engines.vectorize import reconstruct_contours  # noqa: E402

SAMPLES = ROOT / "testdata" / "samples"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def main() -> int:
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No sample images in {SAMPLES}")
        return 1

    totals: Counter[str] = Counter()
    svg_bytes = 0
    failures = 0

    print(f"{len(files)} samples\n")
    for path in files:
        try:
            contours = contours_from_image(
                path, simplify_tolerance=0.5, min_area=20.0
            )
            batch = reconstruct_contours(contours)
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"{path.name:<45} FAILED: {exc}")
            continue

        methods = Counter(r.method for r in batch.results)
        totals.update(methods)
        size = sum(len(r.svg) for r in batch.results)
        svg_bytes += size
        summary = " ".join(f"{name}={count}" for name, count in sorted(methods.items()))
        print(f"{path.name:<45} contours={len(contours):<4} svg={size:>6}B  {summary}")

    print("\nTotals by reconstruction method:")
    for name, count in sorted(totals.items()):
        print(f"  {name:<10} {count}")
    print(f"  {'svg bytes':<10} {svg_bytes}")
    print(f"\nDone: {len(files) - failures}/{len(files)} samples reconstructed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
