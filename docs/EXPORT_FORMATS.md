# Export formats

VectorForge exports the same document in formats that open natively in the
programs you actually use.

| Format | Profile | Opens in |
|---|---|---|
| `.svg` (standard) | native `circle`/`ellipse`/`polygon` | Illustrator, Affinity Designer, Inkscape, Figma |
| `.svg` (flattened) | every shape is a `<path>`, transforms baked | Photoshop, Photopea, most importers |
| `.svg` (blender) | all paths, filled, one `id` per element | Blender `File > Import > SVG` |
| `.pdf` | vector paths, no rasterization | Illustrator, Affinity, Photopea, print |
| `.eps` | PostScript paths | Illustrator, CorelDRAW, older RIPs, LaTeX |

## Why profiles exist

Editors disagree about what they accept. `transform="matrix(...)"` on a shape is
supported by Illustrator and Affinity but is ignored or flattened by several
importers and by Blender's SVG importer. The `flattened` and `blender` profiles
fold the transform into the coordinates and convert every primitive to a cubic
path, so the geometry is identical in every program.

Blender specifics:
- `File > Import > SVG` reads `<path>` elements; `<text>` is ignored, so the
  `blender` profile drops text instead of producing broken objects.
- Set `fill` to get filled curves (faces), `fill="none"` for outlines only.

## How to export

Command line:

```bash
backend/.venv/Scripts/python scripts/export_all_formats.py   # all samples, all formats
```

HTTP API (sidecar):

```
GET /api/v1/projects/{id}/export/svg?profile=blender
GET /api/v1/projects/{id}/export/pdf
GET /api/v1/projects/{id}/export/eps
GET /api/v1/export/formats          # what this build supports
```

## Verification

`scripts/measure_fidelity.py` rasterizes the exported SVG and compares it with
the source mask. Current corpus result: **mean IoU 0.970** over 11 samples
(range 0.87-0.999), i.e. the reconstruction covers ~97% of the source ink.

Known limitation: each contour becomes its own shape, so nested rings are drawn
as separate filled areas rather than cut-outs. Use `fill-rule="evenodd"` in an
editor if you need holes.
