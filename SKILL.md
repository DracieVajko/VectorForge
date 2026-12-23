---
name: vectorforge
description: Work with VectorForge, a desktop vector-reconstruction studio (Rust geometry core, Python FastAPI sidecar, Tauri 2 + React UI) that turns raster images into editable SVG/PDF/EPS with colour reconstruction, OCR text replacement, annotation and brand manuals. Use when the user asks about raster-to-vector conversion, SVG fidelity, or working on this app.
---

# VectorForge

Intelligent Vector Reconstruction Studio: raster in, editable vector out.

## Layout

| Path | What it is |
|---|---|
| `backend/` | Python FastAPI sidecar (`app/api`, `core`, `engines`, `formats`, `projects`, `datasets`, `jobs`, `models`, `providers`, `documentation`) |
| `native/` | Rust geometry core and CLI (`geometry-core`, `svg-core`, `cli`) |
| `apps/desktop/` | Tauri 2 shell + React/Vitest UI |
| `scripts/` | Developer tooling grouped into `checks/`, `fuzz/` and `tools/`, with `debug_all.py` as the runner |
| `docs/` | Specification, rules and plans - read before changing behaviour |

## When to use

- The user wants an image converted to a vector format, or asks why an SVG came out wrong.
- The user is working on this app itself.

## Working on it

```bash
(cd backend && pytest)                         # 618 backend tests
npm test --prefix apps/desktop                 # 46 Vitest UI tests
(cd native && cargo test)                      # Rust geometry core
backend/.venv/Scripts/python scripts/debug_all.py  # the 22-suite gate
```

Check `git status` before and after changes, and run `scripts/debug_all.py`
before committing anything that touches code or docs.

## Cautions

- Fidelity is measured, not assumed: there is a harness against `vtracer`
  (`docs/ENGINE_COMPARISON.md`). Quote its numbers, never make them up.
- Generated output and sample corpora do not belong in a commit.
- Upstream models are tracked in `docs/UPSTREAM_WATCH.md`; do not add a model
  dependency without checking that file.
