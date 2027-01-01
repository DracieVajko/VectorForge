# Changelog

All notable changes to this project are documented here. Format based on Keep a Changelog; versioning follows SemVer once releases exist.

## [Unreleased]

### Added

- Agent interface (`AGENTS.md`, `docs/agent-quickstart.md`): `vectorforge-sidecar agent
  doctor | setup | providers | integrate | mcp`. An MCP server (official `mcp` SDK)
  exposes vectorize, OCR, convert/export, projects, jobs, models and settings to
  Claude, Codex, OpenCode, Cursor and Windsurf. Deleting and downloads over 1 GB
  need `confirm=true`; every change is logged to `agent-audit.log`. The engine
  writes a user-only `agent.json` discovery file so agents can find it.

## [0.3.0]

### Added

- Settings > General > Remove temporary files shows how much space leftover
  files take and removes them after you confirm. Models, projects, settings and
  results are never touched. Old leftovers are also removed when the app starts.
- The app is available in ten languages.

### Changed

- One consistent font and set of text sizes across the whole app.
- Maintenance and security review: dependencies updated and smaller fixes.

## [0.2.3]

### Fixed

- Messages, file paths and errors can be selected and copied again; buttons,
  menus, tabs, toolbars and the canvas stay non-selectable.
- Windows: uninstalling also removes the Start Menu and Startup shortcuts and
  the registry key the app creates itself. Projects and settings are kept.

## [0.2.2]

### Added

- macOS and Linux: Settings > Updates installs the new version (the app in
  Applications, AppImage, deb and rpm) and opens VectorForge again. Before, only
  Windows could do it; other systems opened the download page.

### Fixed

- An update no longer fails after 15 minutes on a slow connection. The download
  stops only when it stalls.
- macOS: the whole app is signed (without an Apple developer account), not only
  its programs. The first start still needs your approval in macOS.
- Windows: a job no longer disappears from the list until the next start, and
  saving it no longer fails, when its file is locked for a moment by another
  program or thread.

## [0.2.1]

### Fixed

- No more thin light lines between neighbouring colours. Every colour now
  continues a little under the ones above it, in SVG, PDF and EPS and with a
  transparent background; the outer shape stays the same.
- Similar dark shades stay separate layers instead of becoming one, also when
  the background is dark.
- Edges follow the picture more closely: long arcs are no longer replaced by a
  few straight lines, and soft edges do not leave specks of a third colour.

## [0.2.0]

### New

- New window: start screen with a sample, clear steps (open, reconstruct,
  export), light and dark theme, four accent colours, three text sizes.
- Slovak and English, chosen by the system or in Settings.
- Update check on request or once a day (off by default). On Windows the
  installer is downloaded, its checksum compared and started.
- Offline mode that the engine itself enforces.
- More pictures at once, in the background.
- Exports ask where to save; a logo manual is one of the formats.

### Fixed

- The installed app on Windows always said the engine was offline.
- Settings did nothing. Each one now works or is gone (GPU, telemetry, community
  sharing, LAN mode, plugins, colour profiles, model options).
- Layer colours are taken from the picture instead of an approximation.
- Work is saved automatically and the app asks before closing unsaved work.
- The engine refuses requests from web pages (`Host` and `Origin` checks) and
  model downloads from private network addresses.

### Removed

- The annotation form, because nothing used what it recorded, and the Czech
  option, which did not translate anything.

## [0.1.0]

Development notes up to the first test version; counts are from their time.

### Fixed

- Windows: the sidecar now accepts requests from the packaged window (`http://tauri.localhost`, the Tauri 2 default). It only allowed the `https` origin, so the installed app always showed “Engine offline”.
- Desktop shell: the startup check now reads the whole `/health` answer. It could read the headers alone, never accept the sidecar, and stop it after 45 seconds, leaving the app without an engine.

### Added

- System integration on Windows, macOS and Linux: typing “VectorForge” in OS search opens the app through a Start Menu shortcut, Applications alias with Launch Services registration, or XDG desktop entry; packaged builds repair a missing search entry once on first launch. Settings → General → System integration shows the entry path and toggles both search registration and a visible per-user start-at-login entry (Startup folder shortcut, LaunchAgent, XDG autostart). Entries left behind by a moved app are repaired on launch, the Windows switch follows Task Manager's enabled/disabled state, and shortcuts work with any letters in the path.
- Cross-platform packaging and onboarding: macOS Intel (`x64`) DMG added beside Apple Silicon, CI builds four native runners, a `v*` tag publishes all installers with `SHA256SUMS` to GitHub Releases, installers expose publisher/license/minimum macOS metadata, Windows NSIS is explicitly per-user, and the desktop shell uses the same platform data directory as the Python sidecar (`%LOCALAPPDATA%\VectorForge`, `~/Library/Application Support/VectorForge`, XDG data home).
- Easy setup: `scripts/setup_dev.py` provisions the backend venv, desktop dependencies and native CLI on Windows/macOS/Linux, `scripts/package_local.py` builds and smoke-tests local installers, and verification scripts (`debug_all.py`, `csp_window_smoke.py`, `e2e_flow.py`, `blender_verify.py`) locate the venv Python and browsers/tools cross-platform. Install guide now has copy-paste Windows/macOS/Linux install steps and per-distro WebKitGTK notes.
- Packaging: the Python sidecar is built as a PyInstaller one-file executable, bundled with the native geometry CLI through Tauri `externalBin`, and started by the desktop shell; MSI/NSIS, AppImage/DEB and DMG artifacts build in CI. A locally extracted MSI was verified end to end (sidecar `/health`, clean process-tree shutdown).
- Gradients are real vector objects in SVG (defs + `url(#id)`), PDF (Type 2 axial shading with a sampled Type 0 function) and EPS (clipped bands), instead of being flattened to one colour.
- OCR endpoint and text replacement: `/api/v1/ocr` uses an external Tesseract runtime, ranks installed fonts against each word, and the optional `ocr_text` reconstruction mode replaces small ordinary text with a real `<text>` element in the closest font. Custom or large lettering stays traced.
- One `smoothing` knob (0..1) scales palette merging, speckle floor, rare-shade folding (`min_color_share`), point simplification, Bézier error and native tolerance; 0.5 reproduces the previous tuned defaults byte for byte.
- Potrace-style corner control: `corner_threshold` is the cosine of the accepted turn angle (20 degrees at smoothing 0, 40 at 0.5, 120 at 1), exposed through the native CLI and the reconstruction API. Short runs of adjacent turns are summed, so an acute corner sampled as two 30-degree vertices stays hard, while a rounded corner spreading its turn over more vertices stays smooth.
- Canvas export is the live scene: the stale reconstruction snapshot was removed, so hiding, moving or recolouring a layer is reflected in SVG/PNG. The detected background is a real locked bottom layer, and the click rectangle follows each layer's geometry instead of the full canvas. Colour edits rewrite both `fill` and `stroke`.
- `.vfd` saves keep existing assets when only the document is saved (the PUT endpoint no longer drops the original image, masks or references), and writes are atomic (temporary file, verified read-back, then replace).
- Model Center lifecycle: `POST /api/v1/models/{id}/install` and
  `DELETE /api/v1/models/{id}` are wired to the download manager, with model-id
  path validation and Install/Remove buttons in the dialog.
- Sidecar hardening: request bodies above 32 MB get HTTP 413 before base64
  decoding, and the Tauri shell now declares a strict Content Security Policy
  (desktop smoke test still required). The shell waits for a real `/health`
  response and logs sidecar stdout/stderr under the app data directory.
- All runtime paths are centralised in `app/paths.py`: temp uploads, logs, models and projects live under one app data folder, and Tesseract is found without editing PATH (`VECTORFORGE_TESSERACT` overrides it).
- Arc path commands (`A`) are now exported: an endpoint arc is converted to cubic Béziers in `formats/paths.py` and used by the PDF/EPS operator builder and the transform baker, instead of failing PDF export after a successful import.
- Multi-file model manifests: `ModelFile(path, url, sha256, size_bytes)` entries are downloaded, resumed and verified as a unit; single-file manifests still work. A bad checksum in any file leaves no installed model.
- Real font matching is visual, not width-only: candidate fonts are shortlisted by advance width and re-ranked by rendered glyph overlap with the OCR crop; `font_family` on the reconstruct request overrides the match with an exact installed family. Tesseract is discovered from common install locations without PATH edits.
- Settings survive a restart via versioned `localStorage`, validated against
  the settings schema; annotations now round-trip through `ProjectDocument`,
  the project API and `.vfd`.
- Desktop UI tests: Vitest + Testing Library (jsdom) with 27 tests for the sidecar client, dialog, status bar, scene composition, geometry bounds, store colour edits, model actions and settings persistence. `npm test` is part of the 19-suite verification and of the CI frontend job.
- Primitive safety: circle/ellipse fits must enclose at least 90% of the fitted area and leave no large angular gap, so a thin interrupted arc no longer becomes a filled disc (fixed a 28.6 -> 9.6 MAE case).
- Spatial background: a scanline flood fill masks background pixels through smooth colour steps and stops at sharp edges; enclosed counters remain drawable and background-coloured shadows no longer punch holes.
- Fidelity harness now reports Edge F1 and Leak beside MAE; corpus mean MAE 6.14, Edge F1 0.948 and 0% leak (vtracer 4.87 / 0.986 / 4.73%). Two-tone line art is quantized with twice the palette entries before merging (otl2h MAE 9.56 -> 2.53 with the same two layers). Colour traces default to `design_passes=false`, which removed the cracks that the mono snap opened between layers (`a pr` F1 0.742 -> 0.921). Corner splitting is measured on the dense contour, so right and acute corners stay hard while rounded arcs stay smooth.
- Review hardening: shared `ExportError` base (`PdfError`/`EpsError`), typed project document in OpenAPI and the TS client with unknown fields preserved, shape validation for catalog/routing/model index JSON, `ProviderError` for transport failures, `VfdFormatError` for unreadable archives, split project validation/storage errors, and image validation on `/api/v1/ocr` (422 instead of 500).

- Initial project scaffold (Phase 0): monorepo layout, documentation pack v0.1.0, Python sidecar skeleton, Rust geometry core skeleton, React desktop UI skeleton, VFD format module and tests.
- Sidecar security baseline: loopback-only binding config, per-session bearer-token middleware for `/api/*`, restricted CORS origins.
- API tests for health, authentication and loopback enforcement (10 backend tests total).
- Safe SVG import/sanitize/export module (`backend/app/formats/svg.py`): allowlisted elements, script and event-handler removal, external-reference blocking, DOCTYPE rejection, size and element limits, with 9 tests.
- SVG render spike in the desktop UI: file import, client-side sanitization, preview on the canvas and clear action.
- Native primitive detection (`native/geometry-core/src/primitives.rs`): least-squares circle fit, PCA line fit and tolerance-based `detect_primitive`, with 6 tests.
- Native contour tooling: Douglas-Peucker simplification and polygon detection (`simplify.rs`), mirror-symmetry detection with ordered-contour correspondence (`symmetry.rs`), 12 tests. Rust suite now 20 tests.
- Ellipse reconstruction (`ellipse.rs`): Halir-Flusser direct least-squares fit, ellipse distance metric, and ellipse support in `detect_primitive` (6 more tests, 26 Rust tests total).
- Bézier reconstruction (`bezier.rs`): Schneider's cubic fitting with least-squares control points, de Casteljau split, SVG path commands (7 tests).
- Constraint solver (`constraints.rs`): iterative projection for equal radius, center alignment, mirror pairs and equal spacing, with a residual report (6 tests; 39 Rust tests total).
- Workflow engine (`backend/app/core/workflow.py`): validated DAG definitions, deterministic topological order, skip cascade, retry, approval gates, cancellation and source inputs (15 tests; 34 backend tests total).
- Reconstruction pipeline (`native/svg-core/src/reconstruct.rs`): contour -> simplify -> exact primitive -> polygon -> Bézier -> polyline fallback, emitting native SVG markup with a method report (9 tests; 46 Rust tests total).
- Model Center (`backend/app/models/`): validated model manifests and catalog, hardware profile detection, RAM/VRAM compatibility filtering, and resumable download with SHA-256 verification, install/remove index (15 tests).
- Provider system (`backend/app/providers/`): capability routing with fallback and disabled providers, OpenAI-compatible adapter with injectable transport for LM Studio / Ollama / llama.cpp / cloud APIs (14 tests).
- VFD document model (`backend/app/formats/document.py`): vector objects, typed relationships, constraints, annotation JSONL log, validation, and unknown-field preservation for forward compatibility (11 tests).
- Sidecar API (`backend/app/main.py`): authenticated endpoints for engines, hardware, models, providers and workflow validation, with per-user data directory configuration (12 API tests).
- Brand manual generator (`backend/app/documentation/manual.py`): SVG bounding box, geometry-derived construction grid, honest "not provided" gaps, escaped HTML output (11 tests).
- SVG export from the document model (`backend/app/export/svg_export.py`): grouped object tree, z-order, native primitives, style allowlist, path data (12 tests).
- Project store and CRUD API (`backend/app/core/projects.py`, `/api/v1/projects`): VFD on disk, id validation against path traversal, list/get/save/delete (13 project tests + 6 API tests).
- SVG import into the document model (`backend/app/formats/svg_import.py`): path parser normalizing to absolute M/L/C/Q/Z, groups, primitives, text, raw-`d` fallback for arcs (14 tests; 136 backend tests total).
- Desktop UI: Settings system with Basic/Advanced/Expert levels and 13 sections, Model Center dialog (hardware + catalog + installed models from the sidecar), typed sidecar API client, and the annotation editor recording AI-suggestion vs. user-correction records (build verified).
- Text recognition and font matching (`backend/app/engines/`): OCR contract with a Tesseract CLI adapter (injectable runner, TSV parsing) and fontTools-based font analysis with candidate ranking for observed text regions (19 tests).
- Raster image import and preprocessing (`backend/app/formats/image.py`): PNG/JPEG/WEBP validation with decompression-bomb limits, alpha flattening, dominant color extraction and tracing preprocessing; local sample corpus in `testdata/samples/` verified by a parametrized test and `scripts/checks/analyze_samples.py` (23 tests).
- Marching-squares contour extraction (`backend/app/engines/contour.py`): binary masks to stitched closed rings with saddle resolution, Douglas-Peucker simplification and area filtering (13 tests; 207 backend tests total).
- Native CLI bridge (`native/cli`): `vectorforge` binary reading JSON contours from stdin and returning reconstructed SVG with a method summary; Python bridge in `backend/app/engines/vectorize.py` with injectable runner (8 tests; 215 backend tests, 49 Rust tests).
- `scripts/checks/reconstruct_samples.py`: full pipeline report over the sample corpus (image -> mask -> contours -> Rust -> SVG).
- Bézier overshoot guard: handles longer than 10x the chord fall back to the Wu/Barsky heuristic (caught by the sample-corpus quality check, where control points landed 6x outside the canvas).
- End-to-end verification scripts: `verify_pipeline.py` (SVG re-parsed by the sanitizer), `check_svg_quality.py` (no coordinates outside the canvas), `check_svg_roundtrip.py` (SVG re-imports into a VFD document). All 11 samples pass; 421 elements/objects round-trip.
- Export formats for real applications: transform baking (`bake.py`), SVG profiles (`standard`/`flattened`/`blender`), vector PDF writer, EPS writer, and `/api/v1/projects/{id}/export/{svg,pdf,eps}` (46 tests; 287 backend tests total).
- Fixed a coordinate-space bug: reconstruction returned contours in the downscaled tracing space while exports declared the original canvas size, so every size-constrained export was wrong by the trace scale.
- `scripts/checks/measure_fidelity.py`: rasterizes the exported SVG and compares it with the source mask. Mean IoU 0.970 over the sample corpus.
- Debug pass over edge cases (36 tests): empty/zero-size/negative geometry, 1x1 and uniform images, 200-level nesting, unicode text, malformed CLI input, script injection through styles.
- Fixed: nested group transforms were dropped by the `flattened`/`blender` SVG profiles, PDF and EPS, so shapes inside transformed groups landed in the wrong place.
- Fixed: text objects were silently dropped from PDF and EPS; they are now written with the Base-14 font.
- `scripts/checks/verify_pdf.py` (pypdf, verification only) and `scripts/checks/e2e_flow.py` (full HTTP flow).
- `scripts/debug_all.py`: runs all 18 verification and fuzz suites in one command (143 s, all pass).
- Blender verification: `scripts/checks/blender_verify.py` imports every exported Blender SVG into Blender 5.3 headless. 22/22 files import as curve objects (up to 133 objects / 2266 points); filled variants come back with `fill_mode=BOTH` and a material.
- Image-to-vector endpoint: `POST /api/v1/reconstruct` accepts a base64/data-URL image and returns the reconstructed SVG plus per-shape method summary (`backend/app/engines/reconstruct.py`, 6 API tests).
- Desktop UI now runs the real pipeline: "Import image" sends the raster to the sidecar and displays the reconstructed vector, with invert toggle and contour/shape statistics.
- Vector editor: zoom (buttons, wheel, Fit, 1:1), pan (pan tool, middle mouse, Alt+drag) and move (move tool, arrow keys), with a toolbar, live zoom percentage and cursor coordinates.
- Layers are real: each row maps to one shape, so visibility and lock toggles change the canvas. Inspector gained colour swatches and offset controls.
- Automatic background detection: dark artwork is no longer traced as its own negative space (7 of 11 samples have dark backgrounds).
- Filled reconstruction: `fill: true` merges shapes into one compound path with `fill-rule="evenodd"`, so inner rings become real holes — text becomes legible and ring logos match the original.
- `scripts/checks/build_comparison.py`: side-by-side page (source, outline SVG, filled SVG) for the whole sample corpus.
- Colour reconstruction (`backend/app/engines/color_trace.py`): palette quantization (16 colours by default), similar-shade merging, median denoise, per-colour tracing and even-odd filled output. Each colour becomes its own editable layer; the dominant border colour is painted as a plain rect instead of a traced path.
- Fast flat-mask marching squares (`backend/app/engines/masktrace.py`) with bounding-box windows, so 16 colour passes stay under two seconds at 640 px.
- UI gained Outline / Filled / **Color** modes with a colour-count control; each colour is a separate layer in the Layers panel.
- Fixed: colour tracing ran on the grayscale preprocessing step, so every result came out monochrome; added `preprocess_color` which preserves RGB.
- Debug rounds 1-3 found and fixed: nested `<svg>` elements were ignored on import; PDF numbers used exponent notation for large coordinates (`1.23457e+06` is invalid PDF); ragged masks raised `IndexError` instead of a clear error; control characters produced invalid XML in SVG/PDF/EPS. Rounds 4-6 found nothing.
- GNU toolchain fallback for Windows machines without MSVC build tools (`cargo +stable-x86_64-pc-windows-gnu test`).
- Full product brief and instructions in `docs/archive/app.txt` (historical context).
- Specification in `docs/` (01–17), including architecture, roadmap, model catalog, geometry engine, learning governance and installer plans.
