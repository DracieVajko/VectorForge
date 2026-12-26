# VectorForge

[![CI](https://github.com/DracieVajko/VectorForge/actions/workflows/ci.yml/badge.svg)](https://github.com/DracieVajko/VectorForge/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Intelligent Vector Reconstruction Studio** — local-first, AI-assisted raster-to-vector reconstruction: a deterministic Rust geometry core, Python orchestration, human-in-the-loop annotation, persistent workflow jobs and validated SVG/PDF/EPS output, wrapped in a native Tauri 2 desktop workspace.

> Working title. A same-named GitHub project with similar focus exists; the brand name must be checked before any public release.

[![VectorForge UI showcase](docs/media/showcase.gif)](docs/UI_SHOWCASE.md)

*Animated tour of the workspace, annotation editor, Settings, Model Center, Jobs, Dataset Studio and reconstruction output — see [UI & output showcase](docs/UI_SHOWCASE.md) for details.*

## Status

- **Specification:** design and requirements pack in [`docs/`](docs/README.md) (v0.1.0).
- **Instructions / full brief (historical):** [`docs/archive/app.txt`](docs/archive/app.txt) - the original brief, kept as context; the current behaviour is documented in `docs/`.
- **Code:** implemented native desktop app — Rust geometry core, Python FastAPI sidecar, Tauri 2 + React UI, colour reconstruction with per-region gradients and background cutout, OCR text replacement (including curved/circular text), thin-stroke centerlines, native primitives and two-circle alpha overlaps, SVG/PDF/EPS export, annotation editor, projects, persistent workflow jobs, Model Center, Dataset Studio and brand manual. Installers are built in CI and bundle the Python sidecar (PyInstaller) and the native geometry CLI.
- **Verification:** 620 backend tests, Rust unit tests, 53 Vitest UI tests, the 22-suite `scripts/debug_all.py` runner, a 13-image sample corpus, and a fidelity harness against vtracer ([`docs/ENGINE_COMPARISON.md`](docs/ENGINE_COMPARISON.md)).
- **Upstream model watch:** [`docs/UPSTREAM_WATCH.md`](docs/UPSTREAM_WATCH.md) tracks Qwen-SVG (no weights/licence yet) and the runnable Unlimited-SVG/ONNX WebGPU candidate; run `scripts/tools/check_upstream_models.py` to refresh their status.
- **Reconstruction rules and tests:** [`docs/RECONSTRUCTION_RULES.md`](docs/RECONSTRUCTION_RULES.md).
- **Roadmap:** [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) turns the external review into P0-P3 milestones with acceptance criteria.

## Install

Prebuilt installers for Windows 10/11 (x64), macOS 11+ (Apple Silicon and
Intel) and Linux (x64) bundle the desktop shell, the Python sidecar and the
native geometry CLI, so Python, Node and Rust are not needed on the target
machine. Release artifacts and `SHA256SUMS` are published on the GitHub
Releases page.

- **Windows:** run `VectorForge_0.2.0_x64-setup.exe` (per-user, no admin);
  SmartScreen → *More info → Run anyway* for the unsigned build.
- **macOS:** open the `aarch64` or `x64` `.dmg`, drag VectorForge to
  *Applications*, then right-click → *Open* once.
- **Linux:** run the `.AppImage` directly, or install the `.deb`/`.rpm`.

After installation, type **VectorForge** in Windows Search, Spotlight,
Launchpad or the Linux app menu to open it; Settings → General → System
integration also manages the search and start-at-login entries. Full
instructions, troubleshooting and OCR notes are in
[`docs/INSTALL.md`](docs/INSTALL.md).

## What this is

VectorForge is not a basic image tracer. It analyses raster or AI-generated artwork, infers objects and geometric intent, reconstructs editable vector geometry, lets the user correct the AI through a clickable annotation interface, and can generate a brand/design manual from the approved document.

Key properties:

- Native desktop application (Tauri 2) for **Windows, Linux and macOS** — not a browser-only web UI.
- **Local-first**: projects, images and learning data stay on the machine unless the user explicitly enables a remote feature.
- **Model weights are never bundled** with the installer. The Model Center downloads models only after installation, with explicit user choice.
- Deterministic geometry engine does the exact math; AI only proposes interpretations, and its output is validated.
- Internal project format `.vfd` keeps editable geometry, annotations, constraints, history and provenance. SVG is a first-class export.

## Repository layout

```
VectorForge/
├── docs/                   # Product/specification pack, install and verification notes
├── docs/media/             # UI screenshots and the animated showcase
├── apps/desktop/           # Tauri 2 + React + TypeScript desktop UI
├── backend/                # Python FastAPI sidecar (orchestration, engines, providers)
├── native/                 # Rust workspace (geometry core, SVG core, geometry CLI)
├── shared/                 # Cross-language schemas and contracts
├── scripts/                # 22-suite verification gate, fuzzing and tooling
├── testdata/               # 13-image sample corpus and expected outputs
├── tests/                  # Reserved for cross-module tests (suites live in backend/tests and native/)
├── packaging/              # Installer strategy and CI bundling notes
└── .github/workflows/      # CI for Windows, Linux and macOS
```

### Component guides

| Component | Guide | What lives there |
|---|---|---|
| Desktop UI | [`apps/desktop/README.md`](apps/desktop/README.md) | Tauri shell, React workspace, tool rail, dialogs, API client |
| Python sidecar | [`backend/README.md`](backend/README.md) | FastAPI routes, reconstruction engines, jobs, projects, datasets, models |
| Native core | [`native/README.md`](native/README.md) | Rust geometry primitives, SVG reconstruction and the `vectorforge` CLI |
| Shared contracts | [`shared/README.md`](shared/README.md) | VFD manifest schema and workflow example |
| Verification tooling | [`scripts/README.md`](scripts/README.md) | 22-suite `debug_all.py` gate, benchmarks, fuzz probes, OpenAPI/lock tooling |
| Packaging | [`packaging/README.md`](packaging/README.md) | Installer formats, bundled executables, CI release flow |
| UI & output showcase | [`docs/UI_SHOWCASE.md`](docs/UI_SHOWCASE.md) | Every UI surface and generated output, with screenshots |
| Tests | [`tests/README.md`](tests/README.md) | Where the test suites live and how to run them |

## Reading order

1. [`docs/01_PRODUCT_BRIEF.md`](docs/01_PRODUCT_BRIEF.md) — vision and scope.
2. [`docs/04_SYSTEM_ARCHITECTURE.md`](docs/04_SYSTEM_ARCHITECTURE.md) — components.
3. [`docs/13_IMPLEMENTATION_ROADMAP.md`](docs/13_IMPLEMENTATION_ROADMAP.md) — phases.
4. [`docs/17_AGENT_IMPLEMENTATION_GUIDE.md`](docs/17_AGENT_IMPLEMENTATION_GUIDE.md) — rules for contributors and coding agents.

## Development quick start

One command sets up the backend virtualenv, desktop dependencies and native
CLI on Windows, macOS and Linux (Python 3.12+, Node.js 22.19+, Rust stable):

```bash
python scripts/setup_dev.py          # add --with-packaging to build installers
cd apps/desktop && npm run tauri dev
```

Manual backend setup (Python 3.12+):

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # Windows; source .venv/bin/activate on macOS/Linux
# Reproducible install (the exact versions used for frozen builds):
pip install -c requirements.lock -e ".[dev]"
uvicorn --factory app.main:create_app --port 8765
```

The sidecar binds to `127.0.0.1` and protects `/api/*` with a per-session bearer token. In the installed desktop app the Tauri shell starts the sidecar and passes both values to the UI automatically. For development (running the backend and Vite separately), set the same token on both sides:

```bash
# backend
set VECTORFORGE_SESSION_TOKEN=dev-token-change-me-0123456789
# frontend (.env.local)
VITE_SIDECAR_TOKEN=dev-token-change-me-0123456789
```

Tests: `python -m pytest` (backend), `cargo test` (native), `npm test` and `npm run build` (desktop UI), `python scripts/debug_all.py` (all 22 suites).

Component-level install, build and test instructions live in the [component guides](#component-guides); the full install walkthrough is in [`docs/INSTALL.md`](docs/INSTALL.md).

For an isolated UI + API run with throwaway test tooling (no permanent dependencies):

```bash
./scripts/testing-suite-on-demand.sh web        # built renderer + isolated sidecar + Playwright/axe
./scripts/testing-suite-on-demand.sh all --keep # UI/API suite + local HTTP security smoke
```

Desktop UI (Node 22.19+; Vitest 5 / Undici 8 require it):

```bash
cd apps/desktop
npm install
npm run dev
```

Native core (Rust):

```bash
cd native
cargo test
```

On Windows machines without MSVC build tools, use the GNU toolchain instead: `rustup toolchain install stable-x86_64-pc-windows-gnu` and `cargo +stable-x86_64-pc-windows-gnu test`. The Tauri desktop shell itself still requires the MSVC toolchain.

## Test data

`testdata/samples/` contains **AI-generated test images** (Gemini and ChatGPT).
They are completely random, invented by the AI without a specific prompt, and
do not represent anything real or any specific object or brand. They exist only
to exercise the import, preprocessing, contour, OCR and font-matching pipelines.
See `testdata/samples/README.md`.

Open `testdata/comparison/index.html` (rebuild with
`backend/.venv/Scripts/python scripts/checks/build_comparison.py`) for a four-column
preview of every sample: source, outline, filled mono and colour.

## Reconstruction quality

Implemented rules, with the test that guards each one, are documented in
[`docs/RECONSTRUCTION_RULES.md`](docs/RECONSTRUCTION_RULES.md). The short
version:

- **Geometry is inferred, not traced.** A wobbly ring becomes a real `<circle>`
  element; a noisy triangle becomes a three-corner polygon; near-straight runs
  become exactly straight Bézier segments; rotated ellipses are baked, never
  wrapped in a `transform`.
- **Text rows share a baseline.** Three or more glyphs of similar height whose
  bottoms agree within 15% are aligned to the median baseline. Descenders stay
  put; centres are never aligned. Counters move with their letter.
- **Colour fidelity.** Max-coverage quantization keeps white wordmarks white;
  perceptually identical shades merge with a hue guard; anti-aliasing fringes
  are folded into the real colour; the background rect uses the sampled border
  colour. Colour layers do not get translated (that would open cracks between
  fills), but shape inference still runs per contour.
- **Background and transparency.** The background is detected as a region,
  including smooth gradients, and can be cut out entirely (`transparent`).
  A flat background becomes a rect; a smooth one becomes a real linear or
  radial SVG gradient. A gradient wordmark can become one compound shape with
  one multi-stop gradient. The desktop UI exports SVG and 2x PNG with real alpha.
- **Per-region gradients.** Each large connected foreground component gets its
  own fitted linear ramp when the fit explains its colours; `colors=0` picks the
  palette size from colour diversity and edge density. A two-gradient benchmark
  scene goes from eight flat facets (MAE 3.22) to two gradient paths (1.18).
- **Full objects and overlap.** Single-ring layers whose native fit is a circle,
  ellipse or polygon are emitted as those elements, not paths. Two overlapping
  circles whose visible regions satisfy full-circle fits are rebuilt as two
  full circles with the solved `fill-opacity`; the synthetic scene renders at
  0.82 MAE. Three-way non-linear blends still fall back to flat facets.
- **Thin strokes are centerlines.** `centerline=true` thins the ink, walks the
  skeleton, joins fragments and emits stroked paths; the benchmark scene drops
  from 1.29 MAE / 0.932 Edge F1 (filled ribbon) to 0.84 / 0.992.
- **Text on arcs.** Letter-like components are fitted to a circle, the annulus
  is unwrapped and read with Tesseract, and one rotated `<text>` per glyph is
  emitted in the matched installed font, weight and ink colour. Straight text
  keeps the horizontal path.
- **Native resolution.** Mono and colour trace up to 2048 px, which is what
  makes 20 px taglines legible.

## Principles

1. No hardcoded AI models — every model is replaceable through the provider interface.
2. Every module has its own API and tests.
3. All AI output is validated before it reaches geometry code.
4. Personal learning and community learning are separate, explicit opt-ins.
5. The application must be usable without cloud connectivity.
6. The brand manual is generated from real geometry data, never invented by a text model.

## License

MIT (see [`LICENSE`](LICENSE)). Model weights are never bundled and keep their
own upstream licenses, recorded in each catalog manifest; downloaded content is
not covered by the project license.

## Showcase

The animated tour at the top is [`docs/media/showcase.gif`](docs/media/showcase.gif)
(1.2 MB, built from real screenshots of the desktop renderer connected to the
local sidecar). Full-size captures and the documentation of every UI surface
and output format are in [`docs/UI_SHOWCASE.md`](docs/UI_SHOWCASE.md).

| Guided workspace | Annotation & intent |
|---|---|
| ![Guided workspace](docs/media/screenshots/workspace.png) | ![Annotation editor](docs/media/screenshots/annotation.png) |
| **Model Center** | **Workflow jobs** |
| ![Model Center](docs/media/screenshots/model-center.png) | ![Workflow Jobs](docs/media/screenshots/jobs.png) |
| **Dataset Studio** | **Source vs reconstructed output** |
| ![Dataset Studio](docs/media/screenshots/datasets.png) | ![Source vs reconstructed vector](docs/media/screenshots/output-reconstruction.png) |

Screenshots use demo catalog, dataset and job entries in an isolated local
data directory; model weights are never bundled and no user data is shown.
