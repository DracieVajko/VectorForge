# 04 — System Architecture

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Architectural style

Local-first modular desktop application with:
- Tauri 2 native shell.
- React + TypeScript bundled frontend.
- Rust command layer for native OS integration and lifecycle.
- Python worker/service for CV, AI orchestration and geometry.
- Optional local inference providers and optional remote providers.
- SQLite project metadata and filesystem/object storage for project assets.
- Optional cloud sync/community services in a separate deployment.

Do not start with a distributed microservice deployment. Use modular packages and process boundaries only where isolation, dependency weight or GPU runtimes justify them.

## 2. High-level components

### Desktop shell
Responsibilities: window lifecycle, filesystem permissions, installer integration, OS dialogs, deep links, app updates, secure IPC and launching/stopping workers.

### Frontend
Responsibilities: canvas, object tree, annotation, project workflow, model center, settings, progress and review UI.

### Application coordinator
Responsibilities: project commands, job orchestration, state transitions, event routing, undo/history and API contracts.

### Vision engine
Responsibilities: preprocessing, object proposals, OCR, masks, contours, color extraction and image measurements.

### Geometry engine
Responsibilities: primitive fitting, curve fitting, constraints, topology checks, simplification and SVG generation.

### AI orchestration
Responsibilities: provider registry, capability routing, prompt templates, structured outputs, schema validation, retries and audit records.

### Learning subsystem
Responsibilities: local correction store, preference profiles, dataset export, opt-in upload queue, training and evaluation.

### Documentation engine
Responsibilities: brand manual data extraction, templates, vector diagrams, PDF/HTML generation.

### Model Center
Responsibilities: model catalog, hardware suitability, downloads, integrity verification, installation, runtime registration and updates.

## 3. Process model

Recommended initial process layout:
- Main Tauri process.
- Python worker sidecar (managed by Tauri).
- Optional separate model runtime process only when a managed runtime is required.
- Existing external runtimes (Ollama/LM Studio) are connected over localhost APIs when user enables them.

The Python worker should expose a versioned local IPC/API endpoint bound only to loopback or use stdio/RPC. It must not expose an unauthenticated network listener on all interfaces. Use an ephemeral token/secret for local IPC if HTTP is used.

## 4. Data flow

1. UI submits `project.create` or `asset.import`.
2. Coordinator stores original asset and metadata.
3. Vision pipeline emits object proposals and masks.
4. AI reasoning produces structured scene graph proposals.
5. User annotations update the scene graph.
6. Geometry engine builds candidate vector document.
7. Constraint solver optimizes soft constraints while preserving hard constraints.
8. Validator scores topology, shape and export validity.
9. UI presents candidate and warnings.
10. Approved result is committed as a new document revision.
11. Optional correction record is written to local learning store.
12. Brand manual generator reads only approved project data.

## 5. Event model

Suggested events:
- `project.created`
- `asset.imported`
- `analysis.started`
- `analysis.progress`
- `objects.proposed`
- `annotation.created`
- `annotation.updated`
- `relationship.updated`
- `reconstruction.started`
- `reconstruction.progress`
- `geometry.candidate.created`
- `validation.completed`
- `revision.approved`
- `export.completed`
- `learning.record.created`
- `model.download.progress`
- `model.install.completed`

Every event has `event_id`, `project_id` where applicable, `timestamp`, `schema_version`, `source_component` and typed payload.

## 6. Storage layout

Default user data directory must follow OS conventions and be configurable:
- Projects: user-selected workspace.
- Model weights: user-selected model directory.
- Cache/temp: OS cache directory.
- Logs: OS application log directory with rotation.
- Settings: OS application config directory.
- Learning data: separate local database/directory, exportable and deletable.

Do not store large model files inside the application install directory. Users must be able to uninstall/reinstall the app without losing project data or model downloads unless they explicitly choose to remove them.

## 7. Local/cloud boundary

Local-only mode must block outbound project/data requests. Remote model use is a separate explicit choice. Community contribution has a separate consent and review step. Cloud services must never be required for opening or editing a local project.

## 8. Reliability

- Jobs have states: queued, running, cancelling, cancelled, failed, completed.
- Checkpoint long tasks.
- Write project revisions atomically.
- Recover from worker crashes.
- Keep original asset immutable.
- Validate file paths and archive contents.
- Limit memory and concurrency based on hardware.
- Support graceful shutdown and resume where possible.

## 9. Security boundaries

Tauri IPC allowlist/capabilities must be minimal. Do not expose arbitrary shell execution to the frontend. Python worker accepts only defined commands. Model download sources are allowlisted or explicitly approved. Verify hashes/signatures where publisher metadata provides them.
