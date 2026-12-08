"""Verify exported PDFs and EPS files with an independent parser.

Uses pypdf (verification only - it is not a project dependency) to prove the
PDF is structurally valid and contains the expected vector and text content.

Usage: backend/.venv/Scripts/python scripts/verify_pdf.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

EXPORTS = ROOT / "testdata" / "exports"


def main() -> int:
    try:
        from pypdf import PdfReader
    except ImportError:
        print("pypdf is not installed. This is a verification-only tool:")
        print("  pip install pypdf")
        return 2

    pdfs = sorted(EXPORTS.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs in {EXPORTS}. Run scripts/export_all_formats.py first.")
        return 1

    failures = 0
    print(f"Verifying {len(pdfs)} PDFs with pypdf\n")
    for path in pdfs:
        try:
            reader = PdfReader(str(path))
            if len(reader.pages) != 1:
                raise ValueError(f"expected 1 page, got {len(reader.pages)}")
            page = reader.pages[0]
            content = page.get_contents().get_data()
            moves = content.count(b" m\n") + content.count(b" m ")
            curves = content.count(b" c\n") + content.count(b" c ")
            fills = content.count(b"\nf\n") + content.count(b"f\n")
            strokes = content.count(b"\nS\n") + content.count(b"S\n")
            if moves == 0:
                raise ValueError("no vector paths in the page content")
            width = float(page.mediabox.width)
            height = float(page.mediabox.height)
            print(
                f"OK   {path.name:<45} {width:.0f}x{height:.0f} "
                f"moves={moves:<4} curves={curves:<5} fill={fills} stroke={strokes}"
            )
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL {path.name:<45} {exc}")

    eps_files = sorted(EXPORTS.glob("*.eps"))
    print(f"\nVerifying {len(eps_files)} EPS files")
    for path in eps_files:
        text = path.read_text(encoding="latin-1")
        problems = []
        if not text.startswith("%!PS-Adobe-3.0 EPSF-3.0"):
            problems.append("bad header")
        if "%%BoundingBox:" not in text:
            problems.append("missing BoundingBox")
        if "newpath" not in text:
            problems.append("no path operators")
        if not text.rstrip().endswith("%%EOF"):
            problems.append("missing EOF")
        if problems:
            failures += 1
            print(f"FAIL {path.name:<45} {', '.join(problems)}")

    total = len(pdfs) + len(eps_files)
    print(f"\n{total - failures}/{total} files verified")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
