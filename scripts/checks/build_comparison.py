"""Build a side-by-side comparison page: source image vs reconstructed SVG.

Produces testdata/comparison/index.html plus the assets it needs, so the page
can be opened directly in a browser.

Usage: backend/.venv/Scripts/python scripts/checks/build_comparison.py
"""

from __future__ import annotations

import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from PIL import Image

from app.engines.color_trace import ColorTraceError, ColorTraceOptions, trace_colors
from app.engines.contour import contours_from_image
from app.engines.regions import filled_svg, outlined_svg
from app.engines.vectorize import reconstruct_contours

SAMPLES = ROOT / "testdata" / "samples"
OUT = ROOT / "testdata" / "comparison"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
PREVIEW_MAX = 520

PRELUDE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>VectorForge — source vs reconstruction</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; padding: 32px; background: #0b0e13; color: #e6e9ef;
         font-family: system-ui, -apple-system, sans-serif; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  p.lead { color: #8b93a1; margin: 0 0 28px; font-size: 14px; }
  .row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 26px;
         background: #151a21; border: 1px solid #232a35; border-radius: 12px; padding: 18px; }
  .row h2 { grid-column: 1 / -1; margin: 0 0 10px; font-size: 14px; font-weight: 600; }
  .row h2 small { color: #8b93a1; font-weight: 400; margin-left: 8px; }
  .pane { display: flex; flex-direction: column; gap: 8px; }
  .pane span { font-size: 12px; color: #8b93a1; text-transform: uppercase;
               letter-spacing: .08em; }
  .sheet { background: #fff; border-radius: 8px; padding: 10px; display: flex;
           align-items: center; justify-content: center; min-height: 220px; }
  .sheet img, .sheet svg { max-width: 100%; max-height: 500px; display: block; }
  .stats { grid-column: 1 / -1; font-size: 12px; color: #8b93a1; border-top: 1px solid #232a35;
           padding-top: 10px; }
  code { color: #5b8cff; }
</style>
</head>
<body>
<h1>Source vs reconstructed vector</h1>
<p class="lead">Left: the AI-generated test image. Right: the SVG rebuilt from it by the
geometry engine. Strokes are shown on white so dark line art is visible.</p>
"""


def build_row(path: Path) -> tuple[str, dict[str, int]] | None:
    with Image.open(path) as image:
        image = image.convert("RGB")
        scale = min(1.0, PREVIEW_MAX / max(image.size))
        preview = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.LANCZOS,
        )
        preview_name = f"{path.stem}-source.png"
        preview.save(OUT / preview_name, format="PNG")

    contours = contours_from_image(path, simplify_tolerance=0.5, min_area=20.0)
    if not contours:
        return None
    batch = reconstruct_contours(contours)
    shapes = [result.svg for result in batch.results]
    with Image.open(path) as image:
        width, height = image.size

    outlined = outlined_svg(shapes, width, height)
    filled = filled_svg(shapes, width, height, fill="#111111")

    colour_svg = ""
    colour_note = "not traced"
    try:
        colour = trace_colors(path, ColorTraceOptions(colors=16))
        # Each row is inlined into one HTML document. Gradient ids are global,
        # so two rows with `vf-background` would resolve to the first one and
        # paint the wrong (or no) gradient. Give every row its own id.
        suffix = "".join(character if character.isalnum() else "-" for character in path.stem)[:40]
        colour_svg = colour.svg.replace("vf-", f"vf-{suffix}-")
        colour_note = f"{len(colour.layers)} colours · {colour.total_shapes} shapes"
    except ColorTraceError as exc:
        colour_note = f"colour trace skipped: {exc}"

    summary = dict(batch.summary)
    stats = " ".join(f"{name} {count}" for name, count in sorted(summary.items()) if name != "total")
    row = f"""<section class="row">
  <h2>{html.escape(path.name)}<small>{width} × {height}</small></h2>
  <div class="pane"><span>source image</span><div class="sheet"><img src="{preview_name}" alt="source"></div></div>
  <div class="pane"><span>outline svg</span><div class="sheet">{outlined}</div></div>
  <div class="pane"><span>filled svg (mono)</span><div class="sheet">{filled}</div></div>
  <div class="pane"><span>colour svg</span><div class="sheet">{colour_svg}</div></div>
  <div class="stats">{len(contours)} contours · {summary.get("total", 0)} mono shapes · {stats} · colour: {colour_note}</div>
</section>
"""
    return row, summary



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No samples in {SAMPLES}")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[str] = []
    totals: dict[str, int] = {}
    for path in files:
        built = build_row(path)
        if built is None:
            print(f"SKIP {path.name}: no contours")
            continue
        row, summary = built
        rows.append(row)
        for key, value in summary.items():
            totals[key] = totals.get(key, 0) + value
        print(f"OK   {path.name:<45} {summary.get('total', 0)} shapes")

    summary_line = " · ".join(f"{k} {v}" for k, v in sorted(totals.items()) if k != "total")
    page = (
        PRELUDE
        + "".join(rows)
        + f'<p class="lead">Totals: {totals.get("total", 0)} shapes — {summary_line}</p>'
        + "\n</body>\n</html>\n"
    )
    atomic_write_text(OUT / "index.html", page)
    print(f"\nwrote {OUT / 'index.html'}")
    print(f"totals: {summary_line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
