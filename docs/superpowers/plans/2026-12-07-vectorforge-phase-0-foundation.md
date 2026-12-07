# VectorForge Phase 0 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish the VectorForge monorepo and an installable empty desktop shell that launches on Windows, Linux and macOS without Python or Node installed on the target machine.

**Architecture:** Tauri 2 desktop shell (Rust) hosting a React + TypeScript UI, with a Python FastAPI sidecar managed by the shell. Native geometry work lives in the Rust workspace; the sidecar owns orchestration, engines and providers. The VFD project container is a versioned ZIP with a manifest and verified integrity.

**Tech Stack:** Tauri 2, React 19, TypeScript, Vite, Tailwind 4, Zustand, Python 3.12, FastAPI, Rust, SQLite.

**Spec:** `app.txt` + `docs/` (documentation pack v0.1.0)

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

### Task 1: Monorepo and documentation baseline

**Files:**
- Create: `README.md`, `ARCHITECTURE.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `.gitignore`, `.editorconfig`
- Create: `docs/` (specification pack), `app.txt` (instructions)
- Create: `apps/`, `backend/`, `native/`, `shared/`, `tests/`, `packaging/`, `scripts/`, `.github/workflows/`

**Interfaces:**
- Consumes: nothing.
- Produces: repository layout every later task assumes.

- [x] Create root project files and monorepo directories.
- [x] Move `app.txt` into the project root.
- [x] Copy the documentation pack into `docs/`.
- [ ] `git init` and first commit (requires user approval).

### Task 2: VFD project container

**Files:**
- Create: `backend/app/formats/vfd.py`
- Test: `backend/tests/test_vfd.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `write_vfd(path, project, assets=None, *, application_version="0.1.0", project_id=None, default_revision="0001") -> VfdManifest` and `read_vfd(path, *, max_uncompressed_bytes=DEFAULT_MAX_UNCOMPRESSED_BYTES, verify_integrity=True) -> VfdArchive`.

- [x] Write failing round-trip test.
- [x] Implement manifest, safe archive read/write with SHA-256 integrity.
- [x] Add traversal, tamper and size-limit tests.
- [x] Run `python -m unittest discover -s tests -v` → 5 tests pass.

### Task 3: Native geometry core skeleton

**Files:**
- Create: `native/Cargo.toml` (workspace), `native/geometry-core/`, `native/svg-core/`

**Interfaces:**
- Consumes: nothing.
- Produces: `Point`, `Circle`, `Bounds` from `vectorforge_geometry_core`; `circle_to_svg`, `document` from `vectorforge_svg_core`.

- [x] Create workspace and dependency-free primitives with unit tests.
- [x] `cargo check --all-targets` passes.
- [x] `cargo test` passes via the GNU toolchain (`cargo +stable-x86_64-pc-windows-gnu test` → 10 tests). This machine lacks the MSVC linker, so the GNU toolchain was installed through rustup as a fallback.
- [x] Primitive detection: least-squares circle fit, PCA line fit, `detect_primitive` with tolerance (6 tests).
- [x] Contour tooling: Douglas-Peucker simplification, polygon detection, shoelace area/perimeter, mirror-symmetry detection with ordered-contour correspondence (12 more tests, 20 Rust tests total).
- [x] Ellipse reconstruction: Halir-Flusser direct least-squares fit + ellipse in `detect_primitive` (26 Rust tests total).
- [x] Bézier fitting: Schneider's algorithm, SVG path commands (7 tests).
- [x] Constraint solver: equal radius, alignment, mirror, equal spacing (6 tests; 39 Rust tests total).
- [x] Workflow engine (DAG): validation, topological order, skip, retry, approval, cancel (15 tests; 34 backend tests total).
- [x] Reconstruction pipeline: contour -> primitive -> polygon -> Bézier -> SVG (9 tests; 46 Rust tests total).
- [x] Model Center: catalog, hardware detection, resumable verified install (15 tests).
- [x] Provider system: capability routing + OpenAI-compatible adapter (14 tests).
- [x] VFD document model with validation and forward-compatible roundtrip (11 tests).
- [x] Sidecar API: engines, hardware, models, providers, workflow validation (12 tests).
- [x] Brand manual generator from real geometry data (11 tests).
- [x] SVG export from the document model (12 tests).
- [x] Project store + CRUD API with path-traversal protection (13 + 6 tests).
- [x] SVG import with path normalization (14 tests; 136 backend tests total).
- [x] Desktop UI: settings system (3 levels, 13 sections), Model Center dialog, typed API client, annotation editor (build verified).

### Task 4: Python sidecar skeleton

**Files:**
- Create: `backend/pyproject.toml`, `backend/app/main.py`, `backend/app/core/engine.py`, `backend/app/core/registry.py`, `backend/app/providers/base.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `GET /health`; `Engine` protocol (`get_schema`, `initialize`, `execute`, `shutdown`); `EngineRegistry.register/get/list`; `AIProvider` protocol.

- [x] Create FastAPI app with health endpoint.
- [x] Define engine and provider contracts.
- [x] Install dependencies in a venv and verify `GET /health` returns 200 (via TestClient).
- [x] Add per-session token middleware and loopback binding config (`app/core/config.py`, `app/main.py`).
- [x] Run `pytest` → 10 tests pass; `ruff check` clean.

### Task 5: Desktop UI skeleton

**Files:**
- Create: `apps/desktop/{package.json,tsconfig.json,vite.config.ts,index.html}`
- Create: `apps/desktop/src/{main.tsx,App.tsx,index.css}`
- Create: `apps/desktop/src/{components,panels,inspector,canvas,stores,services}/…`
- Create: `apps/desktop/src-tauri/{Cargo.toml,build.rs,tauri.conf.json,capabilities/default.json,src/main.rs,src/lib.rs}`

**Interfaces:**
- Consumes: sidecar `GET /health`.
- Produces: workspace shell (layers / canvas / inspector / status bar), Zustand `useWorkspace` store, `checkSidecarHealth()`.

- [x] Create React workspace shell with placeholder canvas and object store.
- [x] Create Tauri 2 shell configuration.
- [x] `npm install && npm run build` verified on Windows (TypeScript check + Vite build); CI covers Linux/macOS.
- [x] SVG render spike: import, client-side sanitize, render and clear an SVG file on the canvas (`svgImport.ts`, `VectorCanvas.tsx`).
- [ ] Tauri `cargo build` with bundle icons and sidecar supervision. Under the GNU toolchain the `tauri` crate build script crashes (STATUS_ACCESS_VIOLATION); Tauri on Windows officially requires MSVC Build Tools, which need admin rights not available in this session.
- [ ] Verify launch on a clean machine without Python or Node.

### Task 6: CI matrix

**Files:**
- Create: `.github/workflows/ci.yml`

- [x] Add Python lint/test matrix, Rust fmt/clippy/test matrix, frontend build.
- [ ] Add Tauri installer build jobs (Windows NSIS/MSI, Linux AppImage/DEB, macOS DMG) once the shell builds.

### Task 7: Phase 0 exit gate

- [ ] Installable empty desktop shell launches on all target OS builds.
- [ ] No model weights included in any artifact.
- [x] Sample SVG import/export round-trip test passes (`backend/app/formats/svg.py`, 9 tests); rendering is handled by the desktop canvas in a later task.
- [x] VFD archive round-trip test passes.
