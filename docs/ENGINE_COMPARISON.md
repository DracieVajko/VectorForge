# Engine comparison: VectorForge vs vtracer

Research note from comparing the colour reconstruction against
[vtracer](https://github.com/visioncortex/vtracer) (the Rust tracer behind many
raster-to-SVG tools). Reproduce with:

```bash
backend/.venv/Scripts/python scripts/compare_colour_fidelity.py
backend/.venv/Scripts/python scripts/compare_engines.py   # side-by-side page
```

The metric rasterizes each SVG with a colour-aware even-odd filler at 700 px and
reports the mean absolute RGB error (MAE) against the source image, plus the
share of pixels within 12 levels of the source.

## Results on the 11-sample corpus

| sample | VectorForge MAE | vtracer MAE | VectorForge compound paths | vtracer paths |
|---|---:|---:|---:|---:|
| 2a5794a4 | 2.86 | 1.53 | 1 | 8 |
| a pr | 2.96 | 2.03 | 9 | 277 |
| bababba5 | 12.96 | 7.61 | 15 | 3364 |
| e72d857c | 3.67 | 4.72 | 1 | 539 |
| 8awvc8awv | 3.62 | 2.98 | 7 | 495 |
| akviyu | 7.02 | 2.28 | 1 | 476 |
| lhj5xelh | 4.20 | 2.65 | 5 | 506 |
| lv7qfblv | 2.26 | 1.47 | 7 | 176 |
| otl2hpot | 28.57 | 3.77 | 2 | 88 |
| rnlk3nrn | 4.90 | 3.13 | 3 | 416 |
| slpn51sl | 1.73 | 1.69 | 4 | 214 |
| **mean** | **6.80** | **3.08** | | |

(vtracer run with its defaults; VectorForge with 16 palette colours and gradient
detection. Each VectorForge row is one `<path>` per colour layer, so the path
count understates the number of rings; the ring counts are in the script output.)

## Interpretation

- Both engines land in the same fidelity class on most samples, while
  VectorForge emits one to three orders of magnitude fewer path elements. That
  is the product goal: editable logo geometry, not a photo-tracing cloud.
- vtracer wins clearly on intricate line-art illustrations (`otl2hpot`,
  `bababba5`): it keeps hundreds of small strokes where our palette merge and
  shape pipeline consolidate them.
- On flat logos (`2a5794a4`, `e72d857c`) the two are close; vtracer's extra
  paths mostly split one design shape into many.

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
