# Implementation Status

**Updated:** 2026-12-08 · **Specification:** docs/ v0.1.0 · **Brief:** app.txt

This file reports what is actually implemented and verified. It never reports a test as
passing unless it was executed.

## Verified evidence (last run)

| Area | Command | Result |
|---|---|---|
| Python backend | `python -m pytest -q` (backend/.venv) | 147 passed |
| Python lint | `ruff check .` | clean |
| Rust geometry | `cargo +stable-x86_64-pc-windows-gnu test` (native/) | 46 passed (37 geometry + 9 svg) |
| Rust lint | `cargo clippy --all-targets -- -D warnings` | clean |
| Rust format | `cargo fmt --all -- --check` | clean |
| Desktop UI | `npm run build` (apps/desktop) | TypeScript + Vite build OK |
| Security | `safe-anything .` | 1 accepted risk (see SECURITY.md) |
| Security | `bandit -r backend/app` | 0 high, 0 medium |
| Dependencies | `npm audit --omit=dev` | 0 vulnerabilities |

> Windows note: this machine has no MSVC linker, so Rust tests run under the GNU toolchain
> (`rustup toolchain install stable-x86_64-pc-windows-gnu`). The Tauri shell still requires the
> MSVC toolchain.

## Implemented

### Native geometry core (`native/geometry-core`, `native/svg-core`)
- Exact primitives: circle (Kasa least squares), ellipse (Halir-Flusser), line (PCA),
  polygon detection, tolerance-based `detect_primitive`.
- Contour tooling: Douglas-Peucker simplification, closed-contour detection, shoelace area,
  perimeter, mirror-symmetry detection with ordered-contour correspondence.
- Cubic Bézier fitting (Schneider) with SVG path output.
- Constraint solver (iterative projection): equal radius, center alignment, mirror pairs,
  equal spacing, residual report.
- End-to-end reconstruction pipeline: contour → simplify → primitive → polygon →
  Bézier → polyline fallback, emitting native SVG markup with a method report.

### Python sidecar (`backend/`)
- FastAPI application factory with loopback-only binding config, per-session bearer token for
  `/api/*`, restricted CORS and an unauthenticated `/health` probe.
- VFD container: ZIP archive with manifest, SHA-256 integrity, traversal/size-limit protection.
- VFD document model: objects, typed relationships, constraints, annotation JSONL log,
  validation, forward-compatible unknown-field preservation.
- Workflow engine (DAG): validation, deterministic topological order, skip cascade, retry,
  approval gates, cancellation, source inputs.
- Model Center: manifest/catalog validation, hardware profile detection, RAM/VRAM compatibility,
  resumable verified downloads, install/remove index.
- Provider system: capability routing with fallback and disabled providers; OpenAI-compatible
  adapter (LM Studio, Ollama, llama.cpp, cloud) with injectable transport.
- SVG import (sanitized, path normalization M/L/C/Q/Z, raw-`d` fallback for arcs) and
  SVG export from the document model.
- Brand manual generator from real geometry (bounding box, construction grid, honest gaps).
- Project store and CRUD API with path-traversal-safe ids; SVG export and manual endpoints.

### Desktop UI (`apps/desktop/`)
- Tauri 2 shell configuration, React 19 + TypeScript + Vite + Tailwind 4 workspace.
- Layers / SVG canvas / inspector layout, SVG import preview, annotation editor recording
  AI suggestions vs. user corrections.
- Settings system with Basic/Advanced/Expert levels across 13 sections.
- Model Center dialog backed by the sidecar API.
- Typed sidecar API client.

## Not implemented yet (by design, next phases)

- Tauri installer builds (.exe/.msi, .AppImage/.deb, .dmg) — blocked on MSVC build tools on this
  machine; CI produces them on native runners.
- Sidecar supervision inside the Tauri shell (spawn, token handoff, health).
- Real AI models and inference (Model Center downloads them after installation; none are bundled).
- VTracer/Potrace integration, image import/preprocessing in the UI.
- Interactive vector editor (node editing, masks), learning lab training, community server.

## Known limitations

- Elliptical arcs in imported SVG paths are preserved verbatim (`d` fallback) instead of being
  converted to structured commands.
- Symmetry detection is O(n² · axes) per contour, bounded by sampling to 128 points.
- The Tauri app cannot be built on this machine without Visual Studio Build Tools (C++ workload).

## Code health (desloppify)

- Initial scan + holistic review of 20 dimensions completed by independent reviewer subagents.
- Strict score after review import: **84.4/100** (plan start 24.3; target 85).
- 11 review findings fixed in this pass (provider protocol, engine context, CORS preflight,
  config loaders, error contracts, service locator, dataclass field sets, annotation extras,
  unused forwarders, VFD manifest rebuild, XSS sink).
- 89 review work items remain open in the queue; the score updates only after the queue is
  cleared and rescanned.
