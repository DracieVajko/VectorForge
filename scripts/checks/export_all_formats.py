"""Export every sample in every supported format and validate the output.

Produces, per sample, into testdata/exports/:
  <name>.svg            standard profile (Illustrator, Affinity, Inkscape)
  <name>-flat.svg       flattened profile (Photoshop, Photopea)
  <name>-blender.svg    all-paths profile (Blender curve import)
  <name>.pdf            vector PDF (print, Illustrator, Affinity, Photopea)
  <name>.eps            EPS (older vector workflows)

Every file is then re-read: SVG through the project sanitizer, PDF through a
structural check (header, xref, EOF, page object), EPS through its DSC header.

Usage: backend/.venv/Scripts/python scripts/checks/export_all_formats.py
"""

from __future__ import annotations

from pathlib import Path

from defusedxml import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]

from app.engines.contour import contours_from_image
from app.engines.vectorize import reconstruct_contours
from app.export.eps import export_eps
from app.export.pdf import export_pdf
from app.export.svg_export import export_svg
from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import parse_svg

SAMPLES = ROOT / "testdata" / "samples"
OUTPUT = ROOT / "testdata" / "exports"
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def atomic_write(target: Path, payload: bytes) -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(payload)
    temp.replace(target)


def document_from_contours(contours, width: int, height: int) -> ProjectDocument:
    batch = reconstruct_contours(contours)
    document = ProjectDocument(project_id="export", name="sample")
    for index, result in enumerate(batch.results, start=1):
        geometry = _geometry_from_svg_snippet(result.svg)
        if geometry is None:
            continue
        document.add_object(
            VectorObject(
                object_id=f"obj-{index}",
                type="primitive" if geometry["type"] != "path" else "path",
                name=f"{result.method}-{index}",
                geometry=geometry,
                style={
                    "fill": "none",
                    "stroke": "#111111",
                    "stroke-width": 1.5,
                },
                z_index=index,
            )
        )
    return document


def _geometry_from_svg_snippet(markup: str) -> dict | None:
    """Turn one reconstructed element back into document geometry."""
    try:
        element = ET.fromstring(markup)
    except ET.ParseError:
        return None
    tag = element.tag.rsplit("}", 1)[-1]
    attrs = element.attrib
    number = lambda key, default=0.0: float(attrs.get(key, default))

    if tag == "circle":
        return {"type": "circle", "cx": number("cx"), "cy": number("cy"), "r": number("r")}
    if tag == "ellipse":
        rotation = 0.0
        transform = attrs.get("transform", "")
        if transform.startswith("rotate("):
            rotation = float(transform[7:].split()[0].rstrip(")"))
        return {
            "type": "ellipse",
            "cx": number("cx"),
            "cy": number("cy"),
            "rx": number("rx"),
            "ry": number("ry"),
            "rotation": rotation,
        }
    if tag == "polygon":
        values = [float(v) for v in attrs.get("points", "").replace(",", " ").split()]
        return {
            "type": "polygon",
            "points": [[values[i], values[i + 1]] for i in range(0, len(values) - 1, 2)],
        }
    if tag == "path":
        return {"type": "path", "d": attrs.get("d", "")}
    return None


def _with_solid_fill(document: ProjectDocument) -> ProjectDocument:
    """Copy of the document where every shape gets a solid grey fill.

    Blender turns filled closed contours into faces; unfilled ones stay
    open curves. This variant is what users want for shaded geometry.
    """
    from dataclasses import replace

    filled = ProjectDocument(project_id=document.project_id, name=document.name)
    for obj in document.objects.values():
        style = dict(obj.style)
        style["fill"] = "#808080"
        style.pop("stroke", None)
        filled.add_object(replace(obj, style=style))
    return filled


def validate_svg(text: str) -> str:
    parse_svg(text)  # raises on invalid or unsafe SVG
    root = ET.fromstring(text)
    return f"{len(list(root))} elements"


def validate_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-1.4"):
        raise ValueError("bad PDF header")
    if b"%%EOF" not in data:
        raise ValueError("missing EOF marker")
    if b"/Type /Page" not in data:
        raise ValueError("missing page object")
    if b"xref" not in data:
        raise ValueError("missing xref table")
    return f"{len(data)} bytes"


def validate_eps(text: str) -> str:
    if not text.startswith("%!PS-Adobe-3.0 EPSF-3.0"):
        raise ValueError("bad EPS header")
    if "%%BoundingBox" not in text:
        raise ValueError("missing BoundingBox")
    return f"{len(text)} bytes"


def main() -> int:
    from PIL import Image

    files = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No samples in {SAMPLES}")
        return 1

    OUTPUT.mkdir(parents=True, exist_ok=True)
    failures = 0
    print(f"{len(files)} samples -> {OUTPUT}\n")

    for path in files:
        try:
            with Image.open(path) as image:
                width, height = image.size
            contours = contours_from_image(path, simplify_tolerance=0.5, min_area=20.0)
            document = document_from_contours(contours, width, height)
            stem = path.stem

            written: list[str] = []

            for profile, suffix in (
                ("standard", ""),
                ("flattened", "-flat"),
                ("blender", "-blender"),
            ):
                svg_text = export_svg(
                    document,
                    profile=profile,
                    width=width,
                    height=height,
                    view_box=f"0 0 {width} {height}",
                )
                atomic_write(OUTPUT / f"{stem}{suffix}.svg", svg_text.encode("utf-8"))
                written.append(f"{suffix or 'std'}:{validate_svg(svg_text)}")

            # Filled Blender variant: closed contours become filled faces there.
            filled = _with_solid_fill(document)
            filled_svg = export_svg(
                filled,
                profile="blender",
                width=width,
                height=height,
                view_box=f"0 0 {width} {height}",
            )
            atomic_write(OUTPUT / f"{stem}-blender-filled.svg", filled_svg.encode("utf-8"))
            written.append(f"filled:{validate_svg(filled_svg)}")

            pdf_bytes = export_pdf(document, width=width, height=height)
            atomic_write(OUTPUT / f"{stem}.pdf", pdf_bytes)
            written.append(f"pdf:{validate_pdf(pdf_bytes)}")

            eps_text = export_eps(document, width=width, height=height)
            atomic_write(OUTPUT / f"{stem}.eps", eps_text.encode("utf-8"))
            written.append(f"eps:{validate_eps(eps_text)}")

            print(f"OK   {stem:<45} " + "  ".join(written))
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL {path.name:<45} {exc}")

    total = len(files) * 5
    print(f"\n{len(files) - failures}/{len(files)} samples exported in 5 formats ({total} files)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
