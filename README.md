# VectorForge

**Intelligent Vector Reconstruction Studio** — AI-assisted raster-to-vector reconstruction, geometric refinement, interactive annotation and brand-manual generation.

> Working title. A same-named GitHub project with similar focus exists; the brand name must be checked before any public release.

## Status

- **Specification:** complete documentation pack in [`docs/`](docs/README.md) (v0.1.0).
- **Instructions / full brief:** [`app.txt`](app.txt).
- **Code:** Phase 0 scaffold only. The vector engine, AI integration and UI are not implemented yet.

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
├── app.txt                 # Full product brief and instructions
├── docs/                   # Complete specification pack (01–17)
├── apps/desktop/           # Tauri 2 + React + TypeScript UI
├── backend/                # Python FastAPI sidecar (orchestration, engines, providers)
├── native/                 # Rust native core (geometry, SVG, rendering)
├── shared/                 # Cross-language schemas and contracts
├── tests/                  # Integration and cross-module tests
├── packaging/              # Installer notes (NSIS/MSI, AppImage/DEB, DMG)
└── .github/workflows/      # CI for Windows, Linux and macOS
```

## Reading order

1. [`docs/01_PRODUCT_BRIEF.md`](docs/01_PRODUCT_BRIEF.md) — vision and scope.
2. [`docs/04_SYSTEM_ARCHITECTURE.md`](docs/04_SYSTEM_ARCHITECTURE.md) — components.
3. [`docs/13_IMPLEMENTATION_ROADMAP.md`](docs/13_IMPLEMENTATION_ROADMAP.md) — phases.
4. [`docs/17_AGENT_IMPLEMENTATION_GUIDE.md`](docs/17_AGENT_IMPLEMENTATION_GUIDE.md) — rules for contributors and coding agents.

## Development quick start (Phase 0)

Backend (Python 3.12+):

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate      # Windows
pip install -e ".[dev]"
uvicorn app.main:app --port 8765
```

The sidecar binds to `127.0.0.1` and protects `/api/*` with a per-session bearer token. For development, set the same token on both sides:

```bash
# backend
set VECTORFORGE_SESSION_TOKEN=dev-token-change-me-0123456789
# frontend (.env.local)
VITE_SIDECAR_TOKEN=dev-token-change-me-0123456789
```

Tests: `python -m pytest` (backend), `cargo test` (native), `npm run build` (desktop UI).

Desktop UI (Node 20+):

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

## Principles

1. No hardcoded AI models — every model is replaceable through the provider interface.
2. Every module has its own API and tests.
3. All AI output is validated before it reaches geometry code.
4. Personal learning and community learning are separate, explicit opt-ins.
5. The application must be usable without cloud connectivity.
6. The brand manual is generated from real geometry data, never invented by a text model.

## License

TBD after dependency and ownership review (see `docs/14_SECURITY_PRIVACY_AND_LICENSING.md`).
