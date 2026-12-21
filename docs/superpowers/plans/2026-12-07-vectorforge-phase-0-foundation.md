# VectorForge Phase 0 — remaining work

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish Phase 0: an installable empty desktop shell that launches on Windows, Linux and macOS without Python or Node installed on the target machine.

**Architecture:** Tauri 2 desktop shell (Rust) hosting a React + TypeScript UI, with a Python FastAPI sidecar managed by the shell. Native geometry work lives in the Rust workspace; the sidecar owns orchestration, engines and providers. The VFD project container is a versioned ZIP with a manifest and verified integrity.

**Tech Stack:** Tauri 2, React 19, TypeScript, Vite, Tailwind 4, Zustand, Python 3.12, FastAPI, Rust, SQLite.

**Spec:** `docs/archive/app.txt` + `docs/` (documentation pack v0.1.0)

## Global Constraints

- Desktop-first: users launch an installed application, not a hosted website.
- Local-first: no project data leaves the machine without explicit consent.
- Never bundle model weights in the installer.
- The local sidecar binds to loopback only, with a per-session auth token.
- AI output is schema-validated and never passed unvalidated to geometry code.
- No hardcoded AI models; every model is replaceable through the provider interface.
- Every geometry and serialization change ships with tests.
- Cross-platform impact is assessed for every change (Windows, Linux, macOS).

## Review Focus

- A `.vfd` archive crafted by an attacker (path traversal, zip bomb): opening it must fail safely, never write outside the project directory or exhaust memory.
- A sidecar crash or restart while the UI is open: the UI must report the state and reconnect, not hang silently.
- A model that returns malformed JSON: the pipeline must reject it with a visible error, never feed geometry code.
- A user with intentional asymmetry in a logo: automatic symmetry must not "fix" it without consent.
- A machine without a supported GPU: the app must still launch and offer CPU-compatible options.

---

### Task 5: Desktop shell (remaining)

**Files:**
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Modify: `apps/desktop/tauri.conf.json`

**Interfaces:**
- Consumes: sidecar `GET /health`.
- Produces: sidecar supervision (spawn, token handoff, health), bundle icons.

- [x] Add bundle icons (`src-tauri/icons/`, generated from `icon-source.png` via `tauri icon`) and verify `tauri.conf.json` bundle settings.
- [x] Implement sidecar supervision in the Tauri shell: spawn the Python sidecar, pass `VECTORFORGE_SESSION_TOKEN`, wait for the port, terminate on exit (`src-tauri/src/sidecar.rs`; compile verification happens in CI, not on this machine).
- [ ] `cargo build` the Tauri app with the MSVC toolchain (requires Visual Studio Build Tools, C++ workload).
- [ ] `npm run tauri build` → verify `.exe`/`.msi` artifacts on Windows.
- [ ] Verify launch on a clean machine without Python or Node installed.

### Task 6: CI installer builds (remaining)

**Files:**
- Modify: `.github/workflows/ci.yml`

- [x] Add Tauri build jobs: Windows (NSIS/MSI), Linux (AppImage/DEB), macOS (DMG) on native runners.
- [x] Upload artifacts and verify no model weights are included.
- [ ] First green CI run on GitHub (requires a push of this workflow).

### Task 10: End-to-end verification over the sample corpus

**Files:**
- Create: `scripts/checks/verify_pipeline.py`, `scripts/checks/check_svg_quality.py`, `scripts/checks/check_svg_roundtrip.py`

- [x] Full pipeline verification: samples -> SVG files, each re-parsed by the project sanitizer (11/11, 421 elements).
- [x] Geometry bounds check: no coordinate outside the canvas (11/11; caught and fixed a real Bézier overshoot bug).
- [x] Round-trip check: reconstructed SVG re-imports into a valid VFD document and re-exports (11/11, 421 objects).
- [ ] Feed reconstructed SVG back into the interactive editor once the canvas renders documents.

### Task 11: Export formats for real applications

**Files:**
- Create: `backend/app/export/bake.py`, `backend/app/export/pdf.py`, `backend/app/export/eps.py`
- Modify: `backend/app/export/svg_export.py`, `backend/app/main.py`
- Create: `scripts/checks/export_all_formats.py`, `scripts/checks/measure_fidelity.py`
- Docs: `docs/EXPORT_FORMATS.md`

- [x] Transform baking: affine matrices folded into coordinates; every primitive converted to a cubic `<path>` (Blender/Photoshop safe).
- [x] SVG profiles: `standard`, `flattened`, `blender` with per-element ids and fills.
- [x] Vector PDF writer (paths, fills, Base-14 font, correct xref) - verified with pypdf.
- [x] EPS writer with DSC header and PostScript path operators.
- [x] HTTP API: `/api/v1/projects/{id}/export/{svg,pdf,eps}` with profile and size parameters.
- [x] Verification over the sample corpus: 55 files, all structurally valid; mean IoU 0.970.
- [ ] Native `.ai` / `.afdesign` files (both programs import the SVG/PDF above reliably).
- [ ] Blender round-trip test on a machine with Blender installed.

### Task 7: Phase 0 exit gate (remaining)

- [ ] Installable empty desktop shell launches on all target OS builds.
- [ ] No model weights included in any artifact.

### Task 8: Text recognition and font matching

**Files:**
- Create: `backend/app/engines/ocr.py`
- Create: `backend/app/engines/typography.py`
- Test: `backend/tests/test_ocr.py`, `backend/tests/test_typography.py`

- [x] OCR contract (`OcrEngine`, `TextRegion`) and Tesseract CLI adapter with injectable runner and TSV parsing (8 tests).
- [x] Font analysis with fontTools: metadata, text advance, region scoring and candidate ranking (11 tests; 170 backend tests total).
- [ ] Wire OCR + font matching into the reconstruction workflow once image import exists.
- [ ] Provide an OCR runtime through the Model Center (Tesseract is not installed on this machine; tests use a fake runner).

### Task 9: Raster image import and sample corpus

**Files:**
- Create: `backend/app/formats/image.py`
- Create: `scripts/checks/analyze_samples.py`
- Test: `backend/tests/test_image.py`

- [x] PNG/JPEG/WEBP import with format and pixel-limit validation (Pillow).
- [x] Dominant color extraction and tracing preprocessing (grayscale, downscale, autocontrast).
- [x] Local sample corpus moved to `testdata/samples/` (11 AI-generated images: logos, text, complex art; provenance documented in `testdata/samples/README.md`) and verified by a parametrized test plus the `scripts/checks/analyze_samples.py` report.
- [x] Contour extraction from the preprocessed image: marchings squares (`backend/app/engines/contour.py`) with 4-connectivity saddle resolution, ring stitching, Douglas-Peucker simplification and area filtering (13 tests).
- [x] Feed the Rust geometry core with the extracted contours (IPC bridge): `native/cli` JSON CLI + `backend/app/engines/vectorize.py` bridge, verified on the sample corpus via `scripts/checks/reconstruct_samples.py` (421 contours → 96 circles, 50 ellipses, 48 polygons, 227 Bézier paths).
