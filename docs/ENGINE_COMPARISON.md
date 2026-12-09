# Engine comparison: VectorForge vs vtracer

Research note from comparing the colour reconstruction against
[vtracer](https://github.com/visioncortex/vtracer) (the Rust tracer behind many
raster-to-SVG tools). Reproduce with:

```bash
backend/.venv/Scripts/python scripts/compare_colour_fidelity.py
backend/.venv/Scripts/python scripts/compare_engines.py   # side-by-side page
```

The metric rasterizes each SVG with a colour-aware even-odd filler at 700 px and
reports:

- **MAE** - mean absolute RGB error against the source (lower is better);
- **Edge F1** - overlap of edge maps within a 2 px tolerance; catches invented
  and lost detail that a colour average hides;
- **Leak** - share of opaque source pixels the output leaves transparent;
  catches seams and holes.

## Results on the 13-sample corpus

| sample | ours MAE | vtracer MAE | ours Edge F1 | vtracer Edge F1 | ours Leak | vtracer Leak |
|---|---:|---:|---:|---:|---:|---:|
| 2a5794a4 | 2.79 | 1.53 | 0.994 | 1.000 | 0% | 0% |
| a pr | 2.96 | 2.03 | 0.742 | 0.992 | 0% | 0% |
| bababba5 | 13.72 | 7.61 | 0.919 | 0.984 | 0% | 0% |
| e72d857c | 3.75 | 4.72 | 0.913 | 0.968 | 0% | 61.47% |
| 8awvc8awv | 4.95 | 2.98 | 0.955 | 0.987 | 0% | 0% |
| akviyu | 7.58 | 2.28 | 0.917 | 0.996 | 0% | 0% |
| lhj5xelh | 3.79 | 2.65 | 0.980 | 0.995 | 0% | 0% |
| lv7qfblv | 2.24 | 1.47 | 0.815 | 0.971 | 0% | 0% |
| otl2hpot | 9.56 | 3.77 | 0.849 | 0.999 | 0% | 0% |
| rnlk3nrn | 4.93 | 3.13 | 0.973 | 0.987 | 0% | 0% |
| slpn51sl | 1.73 | 1.69 | 0.985 | 0.997 | 0% | 0% |
| IMG_9038 | 19.28 | 14.92 | 0.954 | 0.967 | 0% | 0% |
| IMG_9039 | 20.67 | 14.52 | 0.932 | 0.979 | 0% | 0% |
| **mean** | **7.53** | **4.87** | **0.918** | **0.986** | **0%** | **4.73%** |

(vtracer run with its defaults; VectorForge with 16 palette colours, gradient
detection and the spatial background mask. Each VectorForge row is one
`<path>` per colour layer, so the path count understates the number of rings.)

## Interpretation

- Both engines land in the same fidelity class on most samples, while
  VectorForge emits one to three orders of magnitude fewer path elements. That
  is the product goal: editable logo geometry, not a photo-tracing cloud.
- vtracer wins clearly on intricate line-art illustrations (`otl2hpot`,
  `bababba5`) and on gradient-rich illustrations (`a pr`, `lv7qfblv`): it keeps
  hundreds of small strokes and many more colour facets. Our 16-colour layer
  budget deliberately trades that for a small editable file.
- VectorForge never leaks: every opaque source pixel stays covered. vtracer
  leaves 61% of `e72d857c` transparent because it treats that artwork as a
  cut-out - visually fine on white, wrong on any other background.
- `otl2hpot` used to be the worst sample (MAE 28.6). A 270-degree inner ring was
  fitted as a filled circle, painting over the whole plate. The primitive guard
  (a circle must enclose most of its fitted area and have no large angular gap)
  plus the spatial background mask brought it to 9.56 and 0.849 F1.
- The remaining gap on `a pr`/`lv7qfblv` is colour facets, not hairline cracks:
  a same-colour stroke experiment moved F1 from 0.742 to 0.744 only. Closing it
  needs per-region gradients or a larger palette, not a thicker stroke.

## Follow-ups this suggests

1. Line-art mode: for images whose palette is essentially two colours with
   thin strokes, keep more small rings (lower merge, no layer consolidation).
2. Judge illustration-quality cases with this metric before/after each change;
   the mono IoU suite alone cannot see colour loss.

## Survey of existing engines (December 2026)

| Engine | Approach | What is worth borrowing |
|---|---|---|
| Potrace (GPL, C) | 1-bit bitmap -> optimal polygon -> Bézier with corner detection | `alphamax` corner control: a single 0..1.334 knob decides how eagerly corners become curves. We have corner splitting at 60 degrees but no user control. |
| AutoTrace (GPL, C) | Outline **and centerline** tracing | Centerline tracing for line art and handwriting: follow the middle of a stroke instead of outlining it. This is the right model for thin ink, where our outline trace produces fat blobs. |
| VTracer (MIT, Rust) | Colour clustering + stacked or cut-out layers | Stacked vs cut-out as an explicit choice; `watershed` edge-aware clustering; adaptive black/white thresholding for uneven scans. |
| Vecto (Rust) | Shared boundaries, geometry-first | Abutting regions with shared edges, so neighbouring fills cannot leave cracks. |
| ImageTracer.js (JS) | Per-colour layers, polygon + curve fitting | Simple, well-tested layer ordering. |
| OpenVector | Modern colour vectorizer with a public benchmark | The benchmark methodology (below). |
| StarVector, LIVE | Learned / optimization-based vectorization | Research references only; not local-first and not deterministic. |
| Adobe Image Trace, Vector Magic (commercial) | Presets, gradients, live shapes, auto grouping | Presets that map one "detail" slider onto many internals - the same idea as our `smoothing`. |

### Metrics worth adopting

The public `vectorbench` harness scores engines with CIEDE2000 colour
difference, SSIM on luma, Edge F1 (are edges where the source has them),
Leak (opaque source pixels left transparent) and anchor count. Our current
metric is mean absolute RGB error plus shape counts; adding Edge F1 and
Leak would catch the two failure modes we keep hitting - lost thin
detail and seams between layers - much better than MAE alone.

### Reverse-engineering status

- VTracer: installed locally (Python wheel) and compared on the corpus; see the table above.
- Potrace / AutoTrace: source and papers are public; not yet run locally. The concrete
  ports to try are alphamax-style corner control and centerline tracing.
- Commercial engines are black boxes and are only used as behavioural references, never
  decompiled.
