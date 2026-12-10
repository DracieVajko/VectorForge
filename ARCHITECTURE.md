# VectorForge Architecture

This file summarizes module boundaries. The authoritative specification is in [`docs/04_SYSTEM_ARCHITECTURE.md`](docs/04_SYSTEM_ARCHITECTURE.md).

## Layers

| Layer | Technology | Responsibility | Status |
|---|---|---|---|
| Desktop shell | Tauri 2 (Rust) | Window, IPC, installers, OS integration | Implemented |
| UI | React + TypeScript + Vite | Workspace, canvas, inspector, annotation studio, settings, Model Center | Implemented |
| Application API | Python FastAPI (sidecar) | Orchestration, projects, reconstruction and export endpoints | Implemented |
| Vision layer | Pillow preprocessing + classical tracing; optional Tesseract OCR; provider-routed vision models | Masks, colour layers, text regions, classification | Tracing and OCR implemented; provider-routed segmentation/VLM planned |
| Geometry layer | Rust native core + Python orchestration | Primitives, Bézier fitting, constraints, symmetry, topology | Implemented (symmetry detection exists; constraints are stored and validated, not yet solved) |
| AI providers | LM Studio, Ollama, llama.cpp, cloud APIs | Capability-routed model access | OpenAI-compatible adapter and routing implemented; not required for tracing |
| Learning | Local datasets, preference profiles, LoRA experiments | Feedback collection and evaluation | Planned; no learning module in the tree yet |
| Storage | Project files (`.vfd` ZIP archives) and assets | Projects, assets, datasets | Implemented for projects/assets; SQLite learning state planned |

## Boundaries

- The UI never talks to a model directly. `UI → Orchestrator → Provider Manager → Provider`.
- Engines receive upstream workflow outputs through `EngineContext.inputs` (typed `EngineResult` values); `params` stays the node's own configuration.
- Cancellation has one contract: a `CancellationToken` carried in `EngineContext`, checked at cooperative checkpoints (`app/core/cancellation.py`). Providers expose a remote `cancel(job_id)` only where real out-of-band cancellation exists.
- AI output is structured JSON, schema-validated, and never passed unvalidated to geometry code.
- The geometry engine is deterministic and testable without any model.
- Shared geometry-to-path helpers live in `backend/app/formats/paths.py`; engines and exporters both import downward into `formats`, never engines ← export.
- Export is strict: a visible object whose geometry cannot be represented raises `ExportError` (or `PdfError`/`EpsError`) naming its id. Groups and image references are skipped by design.
- The Python sidecar binds to loopback only, with a per-session auth token.
- Model weights live outside the installation directory, managed by the Model Center.

## Data flow

```
Import → Preprocess → Vision analysis → Annotation → Design reasoning
      → Geometry reconstruction → Refinement → Validation
      → Human approval → Documentation → Export (+ optional learning record)
```

Each stage is independently repeatable: changing one annotation recomputes only its dependents.
