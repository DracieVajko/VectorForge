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
  The `-blender-filled.svg` variant is filled for exactly this reason.

**Verified in Blender 5.3**: all 22 exported Blender SVGs import as curve
objects (up to 133 objects / 2266 points per file). Filled variants come back
with `fill_mode = BOTH` and a material, i.e. proper faces.

Blender divides SVG units by 1000, so a 2048 px canvas arrives about 2 units
wide - scale up by 1000 after import.

## How to export

Command line:

```bash
backend/.venv/Scripts/python scripts/checks/export_all_formats.py   # all samples, all formats
```

HTTP API (sidecar):

```
GET /api/v1/projects/{id}/export/svg?profile=blender
GET /api/v1/projects/{id}/export/pdf
GET /api/v1/projects/{id}/export/eps
GET /api/v1/export/formats          # what this build supports
```

## Verification

`scripts/checks/measure_fidelity.py` rasterizes the exported SVG and compares it with
the source mask. Current corpus result: **mean IoU 0.970** over 11 samples
(range 0.87-0.999), i.e. the reconstruction covers ~97% of the source ink.

`scripts/checks/verify_pdf.py` re-parses every generated PDF with **pypdf** and checks
the page size, vector operators and stroke/fill counts. pypdf is a
verification-only tool, not a project dependency:

```bash
backend/.venv/Scripts/python -m pip install pypdf   # verification only
backend/.venv/Scripts/python scripts/checks/verify_pdf.py
```

`scripts/checks/e2e_flow.py` starts the sidecar and runs the whole application flow
over HTTP: sample -> reconstruction -> project save -> export in every format.

`scripts/checks/blender_verify.py` imports every exported Blender SVG into a real
Blender installation (headless) and reports curve, spline and point counts.
Skips cleanly when Blender is not installed. Verified on Blender 5.3: 22/22
files import as curve objects.

`scripts/checks/build_comparison.py` writes `testdata/comparison/index.html`: every
sample next to its outline SVG and its filled SVG, so the result can be judged
by eye instead of by a number.

## Filled output and holes

Tracing returns one ring per boundary, so a letter or a ring-shaped logo
produces an outer ring and an inner ring. Drawn separately, the inner ring
looks like another outline.

`mode: "filled"` (or `fill: true`) merges every shape into one compound path
with `fill-rule="evenodd"`, where an inner ring becomes a real hole. This is
what makes text legible and ring logos look like the original.

## Colour reconstruction

`mode: "color"` (the UI's **Color** button) keeps the artwork's colours:

1. reduce the image to a palette (16 by default) with Pillow's **max-coverage**
   quantizer, which keeps rare high-contrast colours (white wordmarks, brand
   accents) that median cut averaged into the background,
2. merge palette entries that are perceptually the same colour (OkLab distance
   <= 0.09 with a hue guard, so dark navy never folds into dark olive),
3. fold anti-aliasing shades (less than 0.2% of the image) into the nearest real
   colour in OkLab,
4. clean each colour mask with a 3x3 rank filter that removes one-pixel JPEG
   seams but keeps two-pixel glyph strokes,
5. trace one mask per remaining colour at native resolution (up to 2048 px),
6. paint the **sampled border colour** as a plain `<rect>` - not the palette
   entry, which may be a different dark shade,
7. emit one compound, even-odd filled `<path>` per colour.

Colour layers deliberately skip the design-intent translation pass: each layer
is a fragment of one drawing, so moving a fragment opens a crack between fills.
Shape inference (circles, ellipses, polygons, straight Bézier runs) still runs
per contour, and counters (`O`, `A`, `e`) are kept even below the speckle floor.

### Background, gradients and transparency

The background is detected as a region, not as one palette entry: palette
entries that touch the image border and are perceptually adjacent form a graph,
and a breadth-first walk collects the whole smooth gradient. Those entries are
removed from the artwork layers.

- `transparent_background: true` cuts the region out: the SVG has no `<rect>`
  and PNG export keeps a real alpha channel.
- `gradients: true` (default) fits a linear or radial gradient to the background
  pixels. A flat background stays a `<rect>`; a smooth one becomes an editable
  `<linearGradient>` or `<radialGradient>`.
- The desktop UI exposes both switches in the Color toolbar. **Export SVG**
  downloads the artwork; **Export PNG** rasterises it at 2x (up to 4096 px) with
  real transparency.

Gradient fills are used for the background. They are also used for the whole
foreground when every artwork pixel fits one linear multi-stop ramp (a gradient
wordmark such as "Flow"): the foreground becomes one compound shape with one
real `<linearGradient>`, losing the band seams of a dozen flat layers. Logos
with several distinct brand colours fail that fit and keep their colour layers.

Each colour becomes its own editable layer with a real `fill`, absolute path
commands and no transforms - Illustrator, Affinity, Inkscape and Blender all
edit it directly. In the UI every colour appears as a separate layer you can
hide, lock, recolour or move.

Continuous gradients (an AI-generated illustration, for example) cannot be
captured by a flat palette; the result approximates them with bands. Flat
logos, icons and diagrams reconstruct very closely.

## Outline vs filled vs colour

- `outline` - strokes every contour. Useful for line work and for editing
  curves, but holes read as extra outlines.
- `filled` - one black compound shape with real holes.
- `color` - palette layers with their original colours (recommended default).

## Gradients in project documents

A gradient fill is carried in the object style, next to the fill reference:

```json
"style": {
  "fill": "url(#ramp)",
  "gradients": {
    "ramp": {
      "type": "linear",
      "units": "userSpaceOnUse",
      "x1": 0, "y1": 0, "x2": 200, "y2": 0,
      "stops": [
        {"offset": 0, "color": "#ff0000"},
        {"offset": 1, "color": "#0000ff"}
      ]
    }
  }
}
```

- **SVG** export writes the definitions into one `<defs>` block, so the
  `url(#ramp)` reference resolves.
- **PDF** export writes a Type 2 (axial) shading whose function is a sampled
  Type 0 ramp: any number of stops works, and the shading is clipped to the
  object path.
- **EPS** export clips the path and paints 64 bands perpendicular to the
  gradient axis, which works with level-2 PostScript and every EPS consumer.
- `objectBoundingBox` units are not supported yet; such an object falls back
  to its outline instead of a wrong gradient.
