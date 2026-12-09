"""Measure how rare-shade folding affects colour fidelity on the corpus.

Runs the colour trace with several `min_color_share` values and scores each
output against the source with the colour-aware rasterizer from
compare_colour_fidelity. Lower folding keeps more small details (more layers);
higher folding is simpler. Prints MAE and total shapes per setting.

Usage: backend/.venv/Scripts/python scripts/tune_min_color_share.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from PIL import Image  # noqa: E402

import compare_colour_fidelity as metric  # noqa: E402
from app.engines.color_trace import ColorTraceError, trace_colors  # noqa: E402

SAMPLES = ROOT / "testdata" / "samples"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
SHARES = (0.002, 0.001, 0.0005)
MAX_SIDE = 512


def reference(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image = image.convert("RGBA") if image.mode in ("RGBA", "LA", "P") else image.convert("RGB")
        if image.mode == "RGBA":
            backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
            image = Image.alpha_composite(backdrop, image).convert("RGB")
        scale = min(1.0, MAX_SIDE / max(image.size))
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        return image.resize(size, Image.LANCZOS)


def main() -> int:
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    references = {path: reference(path) for path in files}
    print(f"{'min_color_share':>16} {'mean MAE':>9} {'shapes':>7} {'layers':>7}")
    for share in SHARES:
        total = shapes = layers = counted = 0
        for path in files:
            ref = references[path]
            scale = ref.width / Image.open(path).width
            try:
                result = trace_colors(path, colors=16, min_color_share=share, max_side=1024)
            except ColorTraceError as exc:
                print(f"  {path.name} @ {share}: {exc}")
                continue
            rendered = metric.rasterize(result.svg, ref.width, ref.height, scale)
            mae, _ok = metric.error(ref, rendered)
            total += mae
            shapes += result.total_shapes
            layers += len(result.layers)
            counted += 1
        print(f"{share:>16} {total / max(counted, 1):>9.2f} {shapes:>7} {layers:>7}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
