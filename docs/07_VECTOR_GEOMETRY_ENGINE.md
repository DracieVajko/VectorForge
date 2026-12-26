# 07 — Vector Reconstruction and Geometry Engine

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Principle

Do not equate vectorization with tracing. The engine should infer a compact editable representation while preserving the visible design and its topology.

## 2. Pipeline

1. Decode and normalize source image.
2. Estimate background and foreground.
3. Extract color regions and candidate masks.
4. Detect text and semantic regions.
5. Extract contours and skeletons where appropriate.
6. Generate primitive candidates.
7. Fit curves and polygons.
8. Infer relationships and constraints.
9. Ask user or apply profile rules.
10. Optimize geometry.
11. Validate topology and visual similarity.
12. Build SVG scene graph and save VFD revision.

## 3. Preprocessing

- Color-space conversion and normalization.
- Alpha handling.
- Background estimation/removal as optional step.
- Denoising and anti-alias-aware thresholding.
- Multi-scale analysis.
- Preserve source resolution and original pixels.
- Avoid irreversible preprocessing; store derived intermediates separately.

## 4. Segmentation

Use a combination of:
- Connected components and color clustering.
- Contour detection.
- SAM-style promptable segmentation.
- OCR text boxes.
- User-drawn masks and correction strokes.

Segmentation masks are proposals. Users must be able to merge/split and repair them.

## 5. Primitive detection

Candidate methods:
- Circle/ellipse fitting from contour samples.
- Hough transforms for circle/line proposals.
- RANSAC for robust line/circle models.
- Polygon approximation with adaptive tolerance.
- Rectangle and rounded-rectangle fitting.
- Repeated-shape comparison.
- Axis and rotational symmetry analysis.

A primitive is accepted only if its residual error and topology are within task-specific thresholds. Do not force a circle merely because a contour is vaguely round.

## 6. Curve fitting

Use cubic Bézier curves for editable paths. Fit curves using:
- Contour resampling.
- Corner detection.
- Tangent estimation.
- Piecewise curve fitting.
- Error-bounded node reduction.
- Curvature continuity checks.

Keep a balance between low node count and source fidelity. Store the source contour so the user can restore a more faithful approximation.

## 7. Constraint system

Hard constraints:
- Locked object geometry.
- Explicit preserve instruction.
- User-approved parent/child topology.
- Explicitly intentional asymmetry.
- Required connectivity or hole preservation.

Soft constraints:
- Symmetry.
- Equal dimensions.
- Alignment.
- Shared stroke width.
- Consistent corner radius.
- Grid alignment.
- Smoothness.
- Compact node count.

Optimization objective example:

`L = w_visual*L_visual + w_sym*L_sym + w_smooth*L_smooth + w_align*L_align + w_topology*L_topology + w_complexity*L_complexity`

The weights are profile-specific. Hard constraints are not merely high weights; they must be enforced as constraints or post-validated.

## 8. Preserve / Refine / Redesign

### Preserve
Prioritize shape fidelity, color and topology. Only fix obvious raster artifacts or explicitly approved issues.

### Refine
Improve geometry, alignment, smoothness, repeated dimensions and node efficiency while preserving identity.

### Redesign
Offer alternative interpretations and design improvements. Must show differences, preserve user-locked elements and require approval before replacing the main revision.

## 9. Topology validation

Check:
- Number of connected components.
- Holes and compound paths.
- Self-intersections.
- Unexpected overlaps/gaps.
- Fill rules.
- Layer order.
- Stroke joins and caps.
- Clipping and masks.
- Object containment.

## 10. SVG output principles

Prefer native elements where semantically appropriate:
- `<circle>`, `<ellipse>`, `<rect>`, `<line>`, `<polygon>`, `<path>`, `<text>`, `<g>`.
- Use meaningful IDs and layer/group names.
- Preserve editable text when font availability permits.
- If text is converted to outlines, retain original text metadata in VFD.
- Use reusable definitions for repeated shapes.
- Avoid excessive path nodes.
- Avoid embedding the source raster as the only output.
- Keep SVG standards-compliant and test rendering in multiple engines.

## 11. Quality report

Each reconstruction should include:
- Visual similarity.
- Boundary distance.
- Primitive-fit residual.
- Symmetry deviation.
- Node count and complexity.
- Topology warnings.
- Text confidence.
- Editability estimate.
- Human correction count.
- Processing time and model provenance.

No single aggregate score should hide a critical topology or text failure.
