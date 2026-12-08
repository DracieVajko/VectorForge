import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, ".")
N = re.compile(r"-?\d*\.?\d+")
names = [
    "Gemini_Generated_Image_otl2hpotl2hpotl2",
    "2a5794a4-b814-4830-9e1d-578f7f0e1cd0",
    "e72d857c-9704-4f72-b2ad-be995f546029",
]
for name in names:
    p = Path("../testdata/exports") / f"{name}.svg"
    root = ET.fromstring(p.read_text(encoding="utf-8"))
    vals = []
    for e in root.iter():
        for a in ("d", "cx", "cy", "r", "rx", "ry", "points"):
            if a in e.attrib:
                vals += [float(v) for v in N.findall(e.attrib[a])]
    vb = root.attrib.get("viewBox")
    print(f"{name[:42]:<44} viewBox={vb} range={min(vals):.0f}..{max(vals):.0f} elements={len(list(root))}")

    # Also the mask ink fraction from the source
    from app.engines.contour import binary_mask
    from app.formats.image import load_image, preprocess_for_tracing

    sample = next(s for s in Path("../testdata/samples").iterdir() if s.stem == name)
    with load_image(sample) as im:
        proc = preprocess_for_tracing(im)
    mask = binary_mask(proc, 128)
    ink = sum(r.count(True) for r in mask) / (proc.width * proc.height)
    print(f"    source {proc.width}x{proc.height} mask_ink={ink:.1%}")
