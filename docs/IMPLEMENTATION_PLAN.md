# VectorForge implementation plan

Derived from the external repository review (10 December 2026) and the current
tree. The goal is to move from "the reconstruction pipeline works" to "the
editable project workflow is trustworthy", then to the model and learning
layers.

Status at the time of writing: 488 backend tests, 27 UI tests, 19 verification
suites, CI green on Windows/Linux/macOS. Items already finished during the
review follow-up are marked **done**.

## Fixed during this pass

- **UI tests and `npm test` in CI** (the review saw `12b40cf`, before the
  harness): 21 Vitest tests are wired into `.github/workflows/ci.yml` and as
  the 19th `debug_all` suite.
- **License** is MIT (`LICENSE`, and the Rust/Python/npm manifests record it); model weights keep their own upstream licenses.
- **README/CHANGELOG counts and status** now match the tree; the implementation
  plan is linked from the README.
- **P0.1 live-scene export**, **P0.2 asset-preserving saves**, **P1.1 geometry
  hit rectangles**, **P1.2 fill-aware colour editing** are implemented and
  tested in the same pass.
- **Tauri MSRV** aligned to the resolved dependencies (Rust 1.92) and the
  unused `serde` derive dependency removed.
- **P1.3 Model Center lifecycle** is wired: install/remove endpoints, model-id
  path validation and UI action buttons with pending/error state.
- **P1.5 (partial)** request bodies over 32 MB get HTTP 413 before base64
  decoding, and the desktop shell now has a strict CSP. `sidecar.rs` verifies
  `/health` before declaring the backend ready and writes stdout/stderr to a
  local log. All generated paths (temp, logs, models, projects) resolve from
  one app data directory via `app/paths.py`; external Tesseract is discovered
  automatically, including its Windows install location.

## P0 - data integrity and export (do first)

### P0.1 Export must render the edited scene, not the original SVG

**Problem.** `VectorCanvas` keeps `artworkSvg` from reconstruction and exports
it in preference to the edited layers (`exportSource = artworkSvg ??
composeScene(...)`). Moving, hiding or recolouring a layer changes `shapes`
only, so the export still contains the original artwork.

**Fix.**
- Make `composeScene(shapes, width, height)` the only export source.
- Add the detected background as a real, locked bottom layer. Extend
  `ColorTraceResult`/`ReconstructResponse` with the background markup already
  built by `_background_markup`, and prepend it as a `Shape` in the UI.
- Delete `artworkSvg` state; the canvas already previews `shape.svg`, so the
  preview and export become one source of truth.

**Acceptance.**
- Hiding a colour layer removes it from SVG and PNG exports.
- Moving a layer moves it in SVG/PNG.
- Recolouring a layer changes both fill and stroke layers.
- Background is present in the export (rect or gradient).
- Vitest: `composeScene` respects visibility/offset/colour; backend test:
  colour response carries the background markup.

**Files.** `apps/desktop/src/canvas/VectorCanvas.tsx`,
`apps/desktop/src/stores/workspace.ts`,
`backend/app/engines/color_trace.py`, `backend/app/api/schemas.py`,
`backend/app/api/reconstruct_routes.py`.

### P0.2 `.vfd` save must not drop assets

**Done.** Asset preservation on document-only saves, plus atomic writes: a
project is written to a sibling temp file, read back and verified, then
replaced with `os.replace`, so an interrupted write cannot corrupt the saved
project.

**Problem.** `ProjectStore.save(document)` calls `write_vfd(..., assets=None)`
when the caller does not pass assets, so saving a loaded project (the PUT
endpoint always does) replaces the archive without its attachments.

**Fix.**
- When `assets is None` and the archive exists, read it and carry
  `archive.assets` forward.
- Keep explicit `assets={}` as "remove all assets".
- Add an API-level test: create with an asset, PUT the document, reload, asset
  is still there.

**Acceptance.** Asset bytes survive an unrelated document save; a corrupt
previous archive is replaced without crashing.

**Files.** `backend/app/projects/store.py`, `backend/app/formats/vfd.py`,
`backend/tests/test_projects.py`.

### P0.3 Canonical scene graph (follow-up, larger)

The UI `Shape` (an SVG string) and the backend `ProjectDocument` (typed
`VectorObject`s) are still two models. Plan:
1. Add `GET /api/v1/projects/{id}` scene parsing to `VectorObject`/`PathCommand`
   types for imported SVG and reconstruction layers.
2. Generate SVG/PDF/EPS from the document, not from markup strings.
3. Keep the SVG-string representation only as an import/export boundary.
4. Add a round-trip test: reconstruct -> map to document -> save `.vfd` ->
   load -> export equals the previous export.

**Acceptance.** The same document renders identically through the UI preview,
SVG export, PDF export and after a save/load cycle.

## P1 - editor and platform

### P1.1 Real hit-testing

**Problem.** Every layer has a full-canvas transparent `<rect>`, so a click
selects the topmost layer regardless of geometry.

**Fix.** Compute a bounding box per shape from its SVG geometry (new
`canvas/bounds.ts`: path number extraction, circle/ellipse/rect/polygon/line/
text) and use it for the hit rectangle. Fall back to the canvas rect only when
the bounds cannot be parsed.

**Acceptance.** Clicking outside a small shape but inside the canvas selects
nothing; clicking its bbox selects it; overlapping shapes select the topmost.

**Files.** `apps/desktop/src/canvas/bounds.ts`,
`apps/desktop/src/canvas/VectorCanvas.tsx`, `bounds.test.ts`.

### P1.2 Fill-aware colour editing

**Problem.** `setColor` rewrites only `stroke="#..."`; colour layers are
filled, so the swatch changes nothing.

**Fix.** Rewrite both `fill` and `stroke` attributes, including gradient fills
(a solid colour replaces `url(#...)`). Update `Shape.color`.

**Acceptance.** Unit test on a fill layer and a stroke layer; the canvas image
and `composeScene` change accordingly.

### P1.3 Model Center lifecycle API

**Problem.** `ModelManager` can download, verify and remove models, but the
sidecar exposes only list/read routes, so the UI cannot install anything.

**Fix.**
- `POST /api/v1/models/{model_id}/install` -> `ModelManager.install`, 404 for
  unknown ids, 422 for `ModelError`, 200 with the installed record.
- `DELETE /api/v1/models/{model_id}` -> `remove`, idempotent 204.
- Refuse model ids that fail the project-id-style pattern before touching the
  filesystem (also harden `install`/`remove` inside the manager).
- UI: Install/Remove buttons with pending state and a refresh after completion.

**Acceptance.** API tests with a fake manager; UI test with a mocked client.

### P1.4 Multi-file model manifests

**Done.** `ModelFile` (path/url/sha256/size_bytes) is part of `ModelManifest`;
single-file manifests stay valid via `download_files`. `ModelManager.install`
resumes, verifies and activates every file before writing the index, `verify`
checks all of them and `remove` deletes all of them. A checksum failure in any
file leaves no half-installed model.

**Acceptance.** Two-file install/verify/remove and a failed second checksum are
covered by tests; the API reports the combined size and the file list.

### P1.5 Sidecar hardening

- Add a strict Tauri CSP (`default-src 'self'`, `img-src 'self' data: blob:`,
  `style-src 'self' 'unsafe-inline'`, `connect-src 'self'
  http://127.0.0.1:* ipc: http://ipc.localhost`). Verify the desktop build and
  a manual smoke run before release.
- Check `/health` (HTTP 200 + service name) instead of a bare TCP connect;
  write sidecar stdout/stderr to a rotating log under the app data directory.
- Enforce a request-body limit on `/api/v1/reconstruct` and `/api/v1/ocr`
  before base64 decoding (e.g. 32 MB) and validate image dimensions before
  decode where the format exposes them.
- Keep API keys out of JSON settings; use the OS keychain when the provider
  settings screen lands.

**Acceptance.** `cargo build` + desktop smoke run; API tests for 413 and a
missing sidecar log file.

### P1.6 Settings and annotations persistence

- Persist the settings store (theme, smoothing, colour count, recent files)
  through `localStorage` with a versioned schema. **Done**: versioned values
  are validated against the settings schema on load, unknown ids are ignored.
- Add `annotations` to `ProjectDocument` and save/load them with `.vfd`; the
  annotation editor currently keeps them in Zustand only. **Backend done**:
  annotations round-trip through `to_dict`/`from_dict`, the project API and
  `.vfd`; the UI still needs to push its annotation store into the project.
- Add a schema migration hook for future `.vfd` versions. **Open**.

**Acceptance.** Restart restores settings; a save/load cycle keeps annotation
history.

## P2 - vision, workflow and learning

### P2.1 Downloads and runtime registry

- Download manager: validate `Content-Range` on resume, support source mirrors,
  record origin/licence in the manifest, expose progress events.
- Split model / runtime / provider as three registries; the router resolves
  capability -> provider -> runtime -> model.
- Hardware discovery: report CUDA/ROCm/Vulkan/DirectML/CoreML/MLX availability
  and versions separately from GPU names; explain "fits / needs offload /
  unsupported" per model.

### P2.2 OCR/VLM pipeline

- Keep Tesseract as fallback; add PaddleOCR and a VLM (Qwen-VL class) through
  the provider layer.
- Separate text detection, text content, geometry, font matching and semantic
  role. **Local real-font matching is in place**: Tesseract is found without
  PATH edits, candidate fonts are shortlisted by width and re-ranked by the IoU
  of their rendered glyphs against the OCR crop, and `font_family` overrides
  the match when the exact face is known. Never replace brand lettering with a
  similar font automatically; make it a user choice with a preview.
- Expose language selection in the OCR request. **Open**.
- Recognise text on curves/circles, not only horizontal rows. **Open**.

### P2.3 Workflow jobs

- Persistent job manager with checkpoints, cancellation and approval resume.
- Workers: CPU (OpenCV/geometry), GPU (OCR/VLM/segmentation), export, training.
- One job API for the UI, OpenCode and external clients; events for progress,
  logs and completion.

### P2.4 Benchmark v2

Build a ground-truth set from original vector art (not only raster samples):
geometric, symmetric, asymmetric, typography, colour/gradient, icons,
infographics, thin strokes, complex illustrations. Metrics: primitive
precision/recall, circle/ellipse parameter error, Bézier control-point error,
symmetry error, topology, text CER/WER, node count, editable object count.

## P3 - learning and ecosystem

Dataset Studio, Unsloth training manager, teacher/student distillation,
evaluation, plugin SDK, community learning and the complete brand manual
editor. These stay behind the P0-P2 foundation.

## Non-goals for now

- More VLM integrations before the canonical project model and model lifecycle.
- A plugin marketplace or community server.
- Diffusion models or every possible export format.
- Training custom OCR before text detection/content/geometry are separated.

## Verification per milestone

```bash
backend/.venv/Scripts/python.exe -m pytest -q
backend/.venv/Scripts/python.exe -m ruff check backend/app backend/tests
cmd /c "npm test"          # in apps/desktop
cmd /c "npm run build"     # in apps/desktop
backend/.venv/Scripts/python.exe scripts/debug_all.py
```

Every milestone adds its regression test before the full 19-suite run, and the
notes file (`artifacts/RUN_NOTES.md`) records the resume command and decisions.
