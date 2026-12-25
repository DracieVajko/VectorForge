"""Compare VectorForge's colour reconstruction with vtracer (research aid).

Runs both engines on every sample, reports shape counts, distinct fills and
file sizes, and writes a side-by-side page (source, VectorForge, vtracer).

Usage: backend/.venv/Scripts/python scripts/checks/compare_engines.py
"""

from __future__ import annotations

import html
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from PIL import Image

from app.engines.color_trace import ColorTraceError, ColorTraceOptions, trace_colors

SAMPLES = ROOT / "testdata" / "samples"
OUT = ROOT / "testdata" / "comparison"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
PATH = re.compile(r"<path\b")
FILL = re.compile(r'fill="(#[0-9a-fA-F]{3,8}|url\(#[^)]+\))"')


def atomic_write(target: Path, payload: bytes) -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(payload)
    temp.replace(target)


def stats(svg: str) -> tuple[int, int]:
    return len(PATH.findall(svg)), len(set(FILL.findall(svg)))


def main() -> int:
    import vtracer

    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    rows: list[str] = []
    print(
        f"{'sample':<44} {'ours rings':>10} {'ours paths':>10} {'vtr paths':>9} "
        f"{'ours KB':>8} {'vtr KB':>7}"
    )
    for path in files:
        try:
            started = time.perf_counter()
            ours = trace_colors(path, ColorTraceOptions(colors=16))
            ours_time = time.perf_counter() - started
            ours_shapes, _ours_fills = stats(ours.svg)
        except ColorTraceError as exc:
            print(f"{path.name:<44} ours failed: {exc}")
            continue

        started = time.perf_counter()
        vtracer.convert_file(str(path), str(OUT / f"_vtracer-{path.stem}.svg"))
        vtracer_time = time.perf_counter() - started
        vtracer_svg = (OUT / f"_vtracer-{path.stem}.svg").read_text(encoding="utf-8")
        vtracer_shapes, _vtracer_fills = stats(vtracer_svg)

        atomic_write(OUT / f"_ours-{path.stem}.svg", ours.svg.encode("utf-8"))
        print(
            f"{path.name:<44} {ours.total_shapes:>10} {ours_shapes:>10} {vtracer_shapes:>9} "
            f"{len(ours.svg.encode()) // 1024:>8} {len(vtracer_svg.encode()) // 1024:>7}"
        )

        with Image.open(path) as image:
            image = image.convert("RGB")
            image.thumbnail((520, 520), Image.LANCZOS)
            source_name = f"_engines-source-{path.stem}.png"
            image.save(OUT / source_name, format="PNG")

        def suffix(svg: str, path=path) -> str:
            name = "".join(c if c.isalnum() else "-" for c in path.stem)[:40]
            return svg.replace("vf-", f"vf-{name}-")

        rows.append(
            f'<section class="row"><h2>{html.escape(path.name)}'
            f"<small>ours {ours.total_shapes} rings in {len(ours.layers)} layers / {ours_time:.1f}s"
            f" · vtracer {vtracer_shapes} paths / {vtracer_time:.1f}s</small></h2>"
            f'<div class="pane"><span>source</span><div class="sheet"><img src="{source_name}"></div></div>'
            f'<div class="pane"><span>VectorForge</span><div class="sheet">{suffix(ours.svg)}</div></div>'
            f'<div class="pane"><span>vtracer</span><div class="sheet">{vtracer_svg}</div></div>'
            "</section>"
        )

    page = (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        "body{margin:0;padding:24px;background:#0b0e13;color:#e6e9ef;font-family:system-ui}"
        ".row{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:24px;"
        "background:#151a21;border:1px solid #232a35;border-radius:12px;padding:16px}"
        ".row h2{grid-column:1/-1;margin:0;font-size:13px}.row h2 small{color:#8b93a1;"
        "font-weight:400;margin-left:8px}.pane{display:flex;flex-direction:column;gap:6px}"
        ".pane span{font-size:11px;color:#8b93a1;text-transform:uppercase;letter-spacing:.08em}"
        ".sheet{background:#fff;border-radius:8px;padding:8px;display:flex;align-items:center;"
        "justify-content:center;min-height:200px}.sheet img,.sheet svg{max-width:100%;"
        "max-height:520px;display:block}code{color:#5b8cff}"
        "</style></head><body>"
        "<h1 style=\"font-size:20px;margin:0 0 20px\">VectorForge vs vtracer</h1>"
        + "".join(rows)
        + "</body></html>"
    )
    atomic_write(OUT / "engines.html", page.encode("utf-8"))
    print(f"\nwrote {OUT / 'engines.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
