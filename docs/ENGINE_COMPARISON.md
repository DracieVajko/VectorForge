# Engine comparison: VectorForge vs vtracer

Research note from comparing the colour reconstruction against
[vtracer](https://github.com/visioncortex/vtracer) (the Rust tracer behind many
raster-to-SVG tools). Reproduce with:

```bash
backend/.venv/Scripts/python scripts/checks/compare_colour_fidelity.py
backend/.venv/Scripts/python scripts/checks/compare_engines.py   # side-by-side page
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
| 2a5794a4 | 2.81 | 1.53 | 0.994 | 1.000 | 0% | 0% |
| a pr | 1.90 | 2.03 | 0.921 | 0.992 | 0% | 0% |
| bababba5 | 9.29 | 7.61 | 0.957 | 0.984 | 0% | 0% |
| e72d857c | 3.75 | 4.72 | 0.913 | 0.968 | 0% | 61.47% |
| 8awvc8awv | 3.91 | 2.98 | 0.963 | 0.987 | 0% | 0% |
| akviyu | 3.16 | 2.28 | 0.917 | 0.996 | 0% | 0% |
| lhj5xelh | 3.50 | 2.65 | 0.985 | 0.995 | 0% | 0% |
| lv7qfblv | 2.24 | 1.47 | 0.819 | 0.971 | 0% | 0% |
| otl2hpot | 2.53 | 3.77 | 0.996 | 0.999 | 0% | 0% |
| rnlk3nrn | 4.92 | 3.13 | 0.978 | 0.987 | 0% | 0% |
| slpn51sl | 1.50 | 1.69 | 0.985 | 0.997 | 0% | 0% |
| IMG_9038 | 22.24 | 14.92 | 0.929 | 0.967 | 0% | 0% |
| IMG_9039 | 13.17 | 14.52 | 0.978 | 0.979 | 0% | 0% |
| **mean** | **5.76** | **4.87** | **0.949** | **0.986** | **0%** | **4.73%** |

(vtracer run with its defaults; VectorForge with 16 palette colours, gradient
detection and the spatial background mask. Each VectorForge row is one
`<path>` per colour layer, so the path count understates the number of rings.)

The comparison now rasterizes linear and radial gradients properly
(`gradientUnits` and per-stop colours) instead of approximating them by the
middle stop. That is why `IMG_9038` moved from 19.54 to 22.24 without any
geometry change: the old number flattered a flat approximation of its
background. Region gradients improved the gradient-heavy samples instead:
`akviyu` 7.59 -> 3.16 and `bababba5` 11.51 -> 9.29.

## Interpretation

- Both engines land in the same fidelity class on most samples, while
  VectorForge emits one to three orders of magnitude fewer path elements. That
  is the product goal: editable logo geometry, not a photo-tracing cloud.
- vtracer still wins on the intricate engraving illustration (`bababba5`) and
  on the strongest gradient facets (`lv7qfblv`): it keeps hundreds of small
  strokes and many more colour facets. Our 16-colour layer budget deliberately
  trades that for a small editable file.
- VectorForge never leaks: every opaque source pixel stays covered. vtracer
  leaves 61% of `e72d857c` transparent because it treats that artwork as a
  cut-out - visually fine on white, wrong on any other background.
- `otl2hpot` used to be the worst sample (MAE 28.6). A 270-degree inner ring was
  fitted as a filled circle, painting over the whole plate. The primitive guard
  (a circle must enclose most of its fitted area and have no large angular gap)
  plus the spatial background mask brought it to 9.56, the line-art palette
  boost (two neutral colours, light paper dominant) to 2.60, and the dense
  contour corner classifier to 2.53 - better than vtracer's 3.77 with the same
  two output layers.
- `a pr` now beats vtracer on MAE (1.90 vs 2.03). The previous gap was not a
  tracing limitation: direct engine calls used the mono design-intent pass,
  which snapped colour layers independently and opened cracks between fills.
  Colour traces now default to `design_passes=false`; `a pr` Edge F1 went
  0.742 -> 0.921 and `IMG_9039` MAE 20.67 -> 14.53 from that fix alone.
- Region gradients: each large connected foreground component gets its own
  fitted linear ramp when the fit explains its colours (`max_score=0.10`,
  anti-aliased boundary pixels excluded). A two-gradient scene now traces to two
  editable gradient paths with MAE 1.18 instead of eight flat facets at 3.22,
  which is also why `akviyu` fell to 3.16. `colors=0` switches the palette to an
  adaptive size derived from colour diversity and edge density.
- Full objects: single-ring layers that fit a native circle, ellipse or polygon
  are emitted as those SVG elements rather than flattened paths. Two overlapping
  circles whose visible A/B/overlap regions satisfy `A∪O`, `B∪O` full-circle
  fits and `A∩B = O` are rebuilt as two full circles, the top one with the solved
  `fill-opacity`; the synthetic scene renders at 0.82 MAE.
- Why `lv7qf` is not reconstructed as full objects yet: its colour regions were
  measured as non-circular (Kåsa residuals 24-76 px against a 4-8 px limit, area
  ratios 0.32-1.08), so the two-circle alpha model correctly refuses to apply.
  Three-plus overlapping arbitrary shapes with non-linear blend modes remain
  flat facets until a general (non-circle) object model exists.
- Adaptive palette (`colors=0`): the size comes from colour diversity and edge
  density with a floor of 12. On the 13-sample corpus a floor of 12 measured
  F1 0.909 with 7,407 shapes against 0.906/7,484 at 8 and 0.904/7,582 at 16;
  MAE was 5.44, 5.48 and 5.41. Dense engraving gains most (IMG_9038 22.24 ->
  20.87 MAE, F1 0.929 -> 0.967).
- Centerline: thin layers (estimated width below `centerline_max_width`) are
  Zhang-Suen thinned, walked with a straightest-neighbour rule, merged and
  simplified into stroked paths. The benchmark thin-stroke scene drops from
  1.29 MAE / 0.932 Edge F1 (filled outline) to 0.84 / 0.992 with one stroked
  object instead of a ribbon.
- The worst remaining samples (`IMG_9038`, `IMG_9039`, `bababba5`) are dense
  engraving-style artwork, where a 16-colour palette cannot represent the fine
  grey structure. A larger palette helps; the API exposes the choice. With the
  accurate gradient rasterizer, `IMG_9038` is 22.24 (the earlier 19.54 measured
  a flat approximation of its background, not the real output).

## Follow-ups this suggests

1. Line-art mode: implemented as the two-tone palette boost (dark ink on light
   paper, two neutral colours >= 98%). `otl2h` now beats vtracer on MAE with the
   same two layers.
2. Illustration detail: per-region gradients or an adaptive palette for
   gradient-rich artwork (`a pr`, `lv7qfblv`, `bababba5`). A larger palette
   helps (24 colours: `a pr` 2.96 -> 1.85 MAE) at the cost of more layers.
3. Centerline tracing for thin strokes (AutoTrace-style), the remaining model
   gap versus outline tracing on hairline art.
4. Judge illustration-quality cases with this metric before/after each change;
   the mono IoU suite alone cannot see colour loss.

## Survey of existing engines (December 2026)

| Engine | Approach | What is worth borrowing |
|---|---|---|
| Potrace (GPL, C) | 1-bit bitmap -> optimal polygon -> Bézier with corner detection | `alphamax` corner control: ported as `corner_threshold`, a cosine threshold driven by the `smoothing` knob (25/60/140 degrees). |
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

## Qwen-SVG and Unlimited-SVG (December 2026 evaluation)

The user pointed at [QwenLM/Qwen-SVG](https://github.com/QwenLM/Qwen-SVG). It is a
research preview of a unified multimodal generator that writes vision, language and
audio as one SVG document: `<path>` plus `<linearGradient>` for images,
`<animateTransform>` for motion, `<text>` and stroke paths for calligraphy, and
`<cosine>`/`<band>` coefficients decoded by JavaScript for audio.

**Qwen-SVG is not runnable or licensable today.** Checked again on 11 December
2026: the repository tree contains only two READMEs and the 23-page technical
report. There are no weights, no inference or training code, no API, no parameter
count, no benchmark tables, no releases and no `LICENSE` file (GitHub reports
`license: null`). A Hugging Face search finds community Qwen SVG fine-tunes but no
official Qwen-SVG checkpoint. It cannot be integrated, evaluated on our corpus or
shipped. It is tracked in [`docs/UPSTREAM_WATCH.md`](UPSTREAM_WATCH.md).

A search for a runnable equivalent surfaced **Unlimited-SVG** (Baidu ERNIE, 1 Dec
2026), which is the actionable one. Its [project page](https://unlimited-svg.github.io/)
claims fine-grained perception, foreground/background separation, reasoning about
hidden parts behind overlaps and layer-by-layer reconstruction with ~0.5B active
parameters, 1,024 vision tokens for a 2048x2048 image and 10K+ SVG tokens at
real-time speed. The technical report is still "coming soon"; the page shows
qualitative cases, not benchmark tables. It **redraws** an image rather than
tracing it faithfully, so shapes and lettering can differ or be omitted.

| | Qwen-SVG | Unlimited-SVG |
|---|---|---|
| Task | prompt/image/audio -> SVG code | image -> SVG code (`<image> SVG:`) |
| Weights | none | 3.34B stored, ~0.5B active per token (MoE) |
| Download | none | 6.67 GB BF16 PyTorch safetensors, or a 6.37 GB ONNX repo whose browser profile downloads ~2.6 GB (fp16 vision + q4f16 decoder) |
| Runtime | none | PyTorch path: Transformers 4.46.3 + torch 2.6.0, `trust_remote_code=True`, official x86-64 Linux + BF16 NVIDIA GPU. ONNX path: Transformers.js on WebGPU, runs 100% in the browser; the demo is public |
| Licence | none | MIT (weights and ONNX export) |
| Benchmarks | none | none published; the project page is qualitative and the technical report is not out |
| Verdict | monitor only | only candidate for an optional "AI redraw" engine |

**Decision:** do not bundle either engine now. The deterministic tracer remains the
default because it is local-first, CPU-only, measured (5.76 MAE / 0.949 Edge F1 on the
13-sample corpus) and produces our editable document model. Unlimited-SVG becomes a
candidate for an optional Model Center engine only after:

1. a **WebView2 WebGPU spike** proves the ONNX profile runs inside Tauri on Windows
   (the browser demo is the reference; WebView2 GPU support varies by runtime);
2. its SVG output can be normalised into the project document (groups, fills, text,
   no scripts/animations) and compared against our corpus;
3. the ~2.6 GB model download is opt-in through Model Center and isolated from the
   default install;
4. a fidelity/editing benchmark accepts that it redraws rather than traces. It must
   not silently replace the deterministic result; it is a separate "AI redraw"
   engine with a visible preview and an explicit choice.

The ONNX/WebGPU path is the preferred spike because it avoids the 6.7 GB PyTorch
download, `torch` and CUDA. Its input contract is still the official one: pad the
image to 2048x2048, composite alpha on white, greedy decoding (temperature 0) for
diagrams and text, and expect a 1024-unit SVG canvas.

What we borrow conceptually, independent of the models: Qwen-SVG's one `<g>` per
object with gradients as paint, and Unlimited-SVG's layer-order reasoning and real
`<text>` when lettering is clear. Both reinforce the roadmap items for per-region
gradients, full geometric objects and overlap-aware reconstruction.
