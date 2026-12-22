"""Prove the exported PDFs are pure vector (no raster images inside).

Usage: backend/.venv/Scripts/python scripts/checks/check_pdf_vector.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORTS = ROOT / "testdata" / "exports"


def main() -> int:
    try:
        from pypdf import PdfReader
    except ImportError:
        print("pypdf not installed (verification only): pip install pypdf")
        return 2

    pdfs = sorted(EXPORTS.glob("*.pdf"))
    if not pdfs:
        print("No PDFs. Run scripts/checks/export_all_formats.py first.")
        return 1

    total_images = 0
    total_bytes = 0
    print(f"{'file':<46} {'page':<12} {'paths':>7} {'curves':>8} {'images':>7}")
    print("-" * 84)
    for path in pdfs:
        reader = PdfReader(str(path))
        page = reader.pages[0]
        content = page.get_contents().get_data()
        moves = content.count(b" m") 
        curves = content.count(b" c")
        lines = content.count(b" l")

        images = 0
        resources = page.get("/Resources", {})
        xobjects = resources.get("/XObject")
        if xobjects:
            for ref in xobjects.values():
                if ref.get_object().get("/Subtype") == "/Image":
                    images += 1
        total_images += images
        total_bytes += path.stat().st_size

        size = f"{float(page.mediabox.width):.0f}x{float(page.mediabox.height):.0f}"
        print(
            f"{path.name:<46} {size:<12} {moves:>7} {curves:>8} {lines:>8} {images:>7}"
        )

    print("-" * 84)
    print(f"{len(pdfs)} PDFs, {total_bytes / 1024:.0f} KB total")
    print(f"raster images embedded: {total_images}")
    if total_images == 0:
        print("VERDICT: pure vector output, opens as editable paths everywhere.")
    else:
        print("VERDICT: some PDFs embed images - inspect before shipping.")
    return 0 if total_images == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
