"""End-to-end verification: samples -> SVG files that are validated on write.

For each sample it runs the full pipeline, writes the reconstructed SVG to
an output directory, then re-parses that SVG with the project's own
sanitizer to prove the output is well-formed and safe.

Usage (from the project root):
    backend/.venv/Scripts/python scripts/checks/verify_pipeline.py
"""

from __future__ import annotations

from pathlib import Path

from defusedxml import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]

from app.engines.contour import contours_from_image
from app.engines.vectorize import reconstruct_contours
from app.formats.svg import parse_svg

SAMPLES = ROOT / "testdata" / "samples"
OUTPUT = ROOT / "testdata" / "reconstructed"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

SVG_HEADER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
    'width="{w}" height="{h}">\n'
)


def build_document(svg_elements: list[str], width: int, height: int) -> str:
    body = "\n".join(f"  {element}" for element in svg_elements)
    return SVG_HEADER.format(w=width, h=height) + body + "\n</svg>\n"



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No sample images in {SAMPLES}")
        return 1

    from PIL import Image

    OUTPUT.mkdir(parents=True, exist_ok=True)
    failures = 0
    total_elements = 0

    print(f"Verifying {len(files)} samples -> {OUTPUT}\n")
    for path in files:
        try:
            contours = contours_from_image(path, simplify_tolerance=0.5, min_area=20.0)
            batch = reconstruct_contours(contours)
            with Image.open(path) as image:
                width, height = image.size
            document = build_document([r.svg for r in batch.results], width, height)

            target = OUTPUT / f"{path.stem}.svg"
            atomic_write_text(target, document)

            # Validate: XML must parse, root must be svg, sanitizer accepts it.
            etched = ET.fromstring(document)
            assert etched.tag.endswith("svg"), f"{path.name}: root is not <svg>"
            sanitized = parse_svg(document)
            elements = len(list(sanitized.root))
            assert elements > 0, f"{path.name}: no elements survived"

            total_elements += elements
            methods = {}
            for result in batch.results:
                methods[result.method] = methods.get(result.method, 0) + 1
            summary = " ".join(f"{k}={v}" for k, v in sorted(methods.items()))
            print(
                f"OK   {path.name:<45} {target.stat().st_size:>7}B "
                f"{elements:>4} elements  {summary}"
            )
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL {path.name:<45} {exc}")

    print(f"\n{len(files) - failures}/{len(files)} verified, "
          f"{total_elements} SVG elements reconstructed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
