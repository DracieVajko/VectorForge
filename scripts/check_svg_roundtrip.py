"""Round-trip check: reconstructed SVG must re-import into a VFD document.

This proves the output is genuinely usable vector data, not just well-formed
XML: the project's own sanitizer and document importer read every generated
file back into objects.

Usage: backend/.venv/Scripts/python scripts/check_svg_roundtrip.py
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.export.svg_export import export_svg  # noqa: E402
from app.formats.svg_import import document_from_svg  # noqa: E402

RECONSTRUCTED = ROOT / "testdata" / "reconstructed"


def main() -> int:
    files = sorted(RECONSTRUCTED.glob("*.svg"))
    if not files:
        print(f"No reconstructed SVG in {RECONSTRUCTED}")
        return 1

    failures = 0
    kinds: Counter[str] = Counter()
    print(f"{len(files)} files\n")
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
            document = document_from_svg(text, project_id=f"rt-{path.stem}")
            problems = document.validate()
            if problems:
                raise ValueError("; ".join(problems))

            # Export again: the document must serialize back to valid SVG.
            again = export_svg(document)
            if not again.lstrip().startswith("<svg"):
                raise ValueError("re-export is not SVG")

            for obj in document.objects.values():
                kind = obj.geometry.get("type", obj.type)
                kinds[str(kind)] += 1

            print(f"OK   {path.name:<45} objects={len(document.objects):>4} reexport={len(again):>7}B")
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL {path.name:<45} {exc}")

    print("\nObject types imported:")
    for kind, count in sorted(kinds.items()):
        print(f"  {kind:<10} {count}")
    print(f"\n{len(files) - failures}/{len(files)} round-tripped")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
