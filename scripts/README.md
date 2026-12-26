# Verification and research scripts

All Python scripts run from the repository root with the project virtualenv
(Windows: `backend\.venv\Scripts\python.exe`, macOS/Linux:
`backend/.venv/bin/python`). One command creates that virtualenv, installs the
desktop dependencies and builds the native CLI on every OS:

```bash
python scripts/setup_dev.py          # add --with-packaging to build installers
python scripts/setup_dev.py --help
```

Then run a script with the virtualenv interpreter or an activated venv:

```bash
python scripts/<group>/<name>.py     # checks/, fuzz/ or tools/
```

For a throwaway UI/API test run that installs its own Playwright/axe tooling
in gitignored `artifacts/` and cleans up afterwards:

```bash
./scripts/testing-suite-on-demand.sh web        # built renderer + isolated sidecar + axe/interactions
./scripts/testing-suite-on-demand.sh api        # local loopback HTTP security smoke
./scripts/testing-suite-on-demand.sh all --keep # both, keep reports in artifacts/
```

`scripts/debug_all.py` is the single gate; it runs every suite below in
order and exits non-zero if one fails. Optional dependencies (Blender,
vtracer, Chrome/Edge, Tesseract) are detected and skipped or reported by the
suite itself.

## Verification suites (22 in `debug_all.py`)

| Script | What it checks | Needs |
|---|---|---|
| `debug_all.py` | Runs the whole gate on Windows, macOS or Linux and prints PASS/FAIL per suite | Python, npm |
| `checks/analyze_samples.py` | Sample corpus inventory and basic geometry | Pillow |
| `checks/verify_pipeline.py` | Contour -> native core -> SVG pipeline on every sample | native CLI |
| `checks/check_svg_quality.py` | Every coordinate is inside the canvas | — |
| `checks/csp_smoke.py` | CSP policy and production bundle: no inline/remote/eval | built `dist` |
| `checks/csp_window_smoke.py` | Real engine: Tauri WebView2 page list or headless Chrome/Edge with the exact CSP | built app or Chrome/Edge |
| `checks/check_svg_roundtrip.py` | Export -> parse -> same element counts | — |
| `checks/reconstruct_samples.py` | Full reconstruction of all samples | native CLI |
| `checks/export_all_formats.py` | SVG/PDF/EPS/PNG/Blender exports | native CLI |
| `checks/check_pdf_vector.py` | PDFs contain vectors, not an embedded raster | pypdf |
| `checks/measure_fidelity.py` | Rasterize exported SVG and compare ink IoU | native CLI |
| `checks/verify_pdf.py` | Re-parse every PDF with pypdf and report page/object health | pypdf |
| `checks/benchmark_v2.py` | Ground-truth scenes: IoU, CIEDE2000, Edge F1, topology, circles, symmetry, text, nodes | native CLI |
| `checks/e2e_flow.py` | Project create/save/load/export flow | native CLI |
| `fuzz/fuzz_probe.py`, `fuzz/fuzz_probe2.py`, `fuzz/fuzz_probe3.py`, `fuzz/fuzz_probe4.py`, `fuzz/fuzz_probe5.py`, `fuzz/fuzz_probe6.py` | Malformed geometry, SVG, API and model inputs; share `fuzz/fuzz_common.py` | — |
| `checks/blender_verify.py` | Imports exported SVGs in Blender; calls `tools/blender_import_test.py` | Blender |
| `ui tests` (npm) | Vitest component/store tests | npm |

## Research and comparison

| Script | Purpose | Needs |
|---|---|---|
| `checks/compare_colour_fidelity.py` | VectorForge vs vtracer on the 13-sample corpus (MAE, Edge F1, leak) | vtracer |
| `checks/compare_engines.py` | Side-by-side HTML page for the same corpus | vtracer |
| `checks/build_comparison.py` | Four-column source/outline/filled comparison page | native CLI |
| `checks/tune_min_color_share.py` | Sweeps the rare-colour merge threshold | native CLI |
| `checks/svg_path.py` | Shared path-data flattener for the fidelity scripts | — |

## Tooling

| Script | Purpose |
|---|---|
| `setup_dev.py` | One-command cross-platform dev setup: backend venv + locked deps, npm install, native CLI |
| `package_local.py` | Builds the Windows/macOS/Linux installer for the current host through Tauri |
| `tools/collect_release.py` | Checks tag, version and installer names, writes `SHA256SUMS` and release notes (CI) |
| `tools/export_openapi.py` | Writes `apps/desktop/openapi.json` for TypeScript generation |
| `tools/make_sample.py` | Draws the sample logo that ships with the app (`apps/desktop/public/sample.png`). |
| `tools/lock_backend_requirements.py` | Regenerates `backend/requirements.lock` |
| `tools/smoke_sidecar.py` | Health, token, window origin, reconstruction, export and job smoke test for a packaged sidecar (CI) |
| `tools/blender_import_test.py` | Blender-side import helper used by `checks/blender_verify.py` |
| `tools/blender_fill_test.py` | Manual fill/overlap probe for one SVG |
| `tools/check_upstream_models.py` | Network check for Qwen-SVG weights/licence and Unlimited-SVG/ONNX releases; not in `debug_all` |
| `tools/http_security_smoke.py` | Loopback-only dynamic HTTP security checks (auth, CORS, docs, JSON/body caps, traversal, non-ASCII token); run by `testing-suite-on-demand.sh api` |
| `testing-suite-on-demand.sh` | Ephemeral Playwright + axe UI/API integration (`web`) and local HTTP security smoke (`api`/`security`) with isolated demo data; supports `all`, `--keep`, `--headed` |

## Generated output

`artifacts/` (ignored by git) holds run notes, benchmark JSON, CSP reports and
the current comparison pages. `testdata/exports/`, `testdata/reconstructed/`,
`testdata/e2e*/` and `testdata/comparison/` are generated and ignored; the
source samples in `testdata/samples/` are committed.

A test (`backend/tests/test_scripts_index.py`) fails when a new script is added
without a row in this file.
