# VectorForge Architecture

This file summarizes module boundaries. The authoritative specification is in [`docs/04_SYSTEM_ARCHITECTURE.md`](docs/04_SYSTEM_ARCHITECTURE.md).

## Layers

| Layer | Technology | Responsibility |
|---|---|---|
| Desktop shell | Tauri 2 (Rust) | Window, IPC, installers, OS integration |
| UI | React + TypeScript + Vite | Workspace, canvas, inspector, annotation studio, settings, Model Center |
| Application API | Python FastAPI (sidecar) | Orchestration, projects, reconstruction and export endpoints |
| Vision layer | Pillow preprocessing + provider-routed vision models (SAM-family segmentation, OCR, VLMs) | Object proposals, masks, text, classification |
| Geometry layer | Rust native core + Python orchestration | Primitives, Bézier fitting, constraints, symmetry, topology |
| AI providers | LM Studio, Ollama, llama.cpp, cloud APIs | Capability-routed model access |
| Learning | Local datasets, preference profiles, LoRA experiments | Feedback collection and evaluation |
| Storage | Project files (`.vfd` ZIP archives) and assets; SQLite planned for local learning state | Projects, assets, personal datasets |

## Boundaries

- The UI never talks to a model directly. `UI → Orchestrator → Provider Manager → Provider`.
- Engines receive upstream workflow outputs through `EngineContext.inputs` (typed `EngineResult` values); `params` stays the node's own configuration.
- Cancellation has one contract: a `CancellationToken` carried in `EngineContext`, checked at cooperative checkpoints (`app/core/cancellation.py`). Providers expose a remote `cancel(job_id)` only where real out-of-band cancellation exists.
- AI output is structured JSON, schema-validated, and never passed unvalidated to geometry code.
- The geometry engine is deterministic and testable without any model.
- The Python sidecar binds to loopback only, with a per-session auth token.
- Model weights live outside the installation directory, managed by the Model Center.

## Data flow

```
Import → Preprocess → Vision analysis → Annotation → Design reasoning
      → Geometry reconstruction → Refinement → Validation
      → Human approval → Documentation → Export (+ optional learning record)
```

Each stage is independently repeatable: changing one annotation recomputes only its dependents.
