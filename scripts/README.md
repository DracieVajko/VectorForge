# Verification and research scripts

All scripts run from the repository root with the project virtualenv:

```bash
backend/.venv/Scripts/python scripts/<name>.py
```

`scripts/debug_all.py` is the single gate; it runs every suite below in
order and exits non-zero if one fails. Optional dependencies (Blender,
vtracer, Chrome/Edge, Tesseract) are detected and skipped or reported by the
suite itself.

## Verification suites (22 in `debug_all.py`)

| Script | What it checks | Needs |
|---|---|---|
| `debug_all.py` | Runs the whole gate and prints PASS/FAIL per suite | Python, npm |
| `analyze_samples.py` | Sample corpus inventory and basic geometry | Pillow |
| `verify_pipeline.py` | Contour -> native core -> SVG pipeline on every sample | native CLI |
| `check_svg_quality.py` | Every coordinate is inside the canvas | — |
| `csp_smoke.py` | CSP policy and production bundle: no inline/remote/eval | built `dist` |
| `csp_window_smoke.py` | Real engine: Tauri WebView2 page list or headless Chrome/Edge with the exact CSP | built app or Chrome/Edge |
| `check_svg_roundtrip.py` | Export -> parse -> same element counts | — |
| `reconstruct_samples.py` | Full reconstruction of all samples | native CLI |
| `export_all_formats.py` | SVG/PDF/EPS/PNG/Blender exports | native CLI |
| `check_pdf_vector.py` | PDFs contain vectors, not an embedded raster | pypdf |
| `measure_fidelity.py` | Rasterize exported SVG and compare ink IoU | native CLI |
| `verify_pdf.py` | Re-parse every PDF with pypdf and report page/object health | pypdf |
| `benchmark_v2.py` | Ground-truth scenes: IoU, CIEDE2000, Edge F1, topology, circles, symmetry, text, nodes | native CLI |
| `e2e_flow.py` | Project create/save/load/export flow | native CLI |
| `fuzz_probe.py`, `fuzz_probe2.py`, `fuzz_probe3.py`, `fuzz_probe4.py`, `fuzz_probe5.py`, `fuzz_probe6.py` | Malformed geometry, SVG, API and model inputs; share `fuzz_common.py` | — |
| `blender_verify.py` | Imports exported SVGs in Blender; calls `blender_import_test.py` | Blender |
| `ui tests` (npm) | Vitest component/store tests | npm |

## Research and comparison

| Script | Purpose | Needs |
|---|---|---|
| `compare_colour_fidelity.py` | VectorForge vs vtracer on the 13-sample corpus (MAE, Edge F1, leak) | vtracer |
| `compare_engines.py` | Side-by-side HTML page for the same corpus | vtracer |
| `build_comparison.py` | Four-column source/outline/filled comparison page | native CLI |
| `tune_min_color_share.py` | Sweeps the rare-colour merge threshold | native CLI |
| `svg_path.py` | Shared path-data flattener for the fidelity scripts | — |

## Tooling

| Script | Purpose |
|---|---|
| `export_openapi.py` | Writes `apps/desktop/openapi.json` for TypeScript generation |
| `lock_backend_requirements.py` | Regenerates `backend/requirements.lock` |
| `smoke_sidecar.py` | Health/auth/reconstruction smoke test for a packaged sidecar (CI) |
| `blender_import_test.py` | Blender-side import helper used by `blender_verify.py` |
| `blender_fill_test.py` | Manual fill/overlap probe for one SVG |
| `check_upstream_models.py` | Network check for Qwen-SVG weights/licence and Unlimited-SVG/ONNX releases; not in `debug_all` |

## Generated output

`artifacts/` (ignored by git) holds run notes, benchmark JSON, CSP reports and
the current comparison pages. `testdata/exports/`, `testdata/reconstructed/`,
`testdata/e2e*/` and `testdata/comparison/` are generated and ignored; the
source samples in `testdata/samples/` are committed.

A test (`backend/tests/test_scripts_index.py`) fails when a new script is added
without a row in this file.
