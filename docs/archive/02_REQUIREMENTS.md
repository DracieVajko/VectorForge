# 02 — Product and Engineering Requirements

Priorities: **P0** release blocker, **P1** important, **P2** later.

## Functional requirements

### Import and project
- FR-001 P0: Import PNG, JPG/JPEG, WebP.
- FR-002 P1: Import PDF pages and existing SVG as reference inputs.
- FR-003 P1: Support drag-and-drop and clipboard paste.
- FR-004 P0: Create, save, reopen, duplicate and version `.vfd` projects.
- FR-005 P0: Preserve the original source image in the project unless user removes it.
- FR-006 P1: Support multiple artboards/pages.

### Generation
- FR-010 P2: Optional connection to image-generation providers.
- FR-011 P1: Store prompt, provider, model identifier and generation settings as provenance when available.
- FR-012 P0: Allow importing an externally generated image without requiring an image-generation provider.

### Vision and annotation
- FR-020 P0: Detect candidate regions, objects, text and boundaries.
- FR-021 P0: Provide point/box-based interactive object selection and mask refinement.
- FR-022 P0: Let users rename, classify, merge, split, group, lock and reorder objects.
- FR-023 P0: Support object relationships: contains, part_of, aligned_with, symmetric_to, same_geometry_as, overlaps, connected_to, preserve and intentionally_asymmetric.
- FR-024 P0: Display confidence, evidence and a preview for important AI proposals.
- FR-025 P1: Support manual drawing and editing of masks.

### Reconstruction and editing
- FR-030 P0: Convert masks/contours into editable vector objects.
- FR-031 P0: Fit circles, ellipses, lines, rectangles and polygons where supported by evidence.
- FR-032 P0: Fit smooth Bézier curves for organic boundaries.
- FR-033 P0: Support hard constraints and soft optimization constraints.
- FR-034 P0: Preserve holes, overlaps, connectivity and layer ordering where detected.
- FR-035 P0: Offer Preserve, Refine and Redesign profiles.
- FR-036 P0: Provide before/after and overlay comparison.
- FR-037 P1: Provide node editing and object-level transforms.
- FR-038 P1: Maintain undo/redo and non-destructive history.

### Export
- FR-040 P0: Export SVG with editable semantic elements and layers.
- FR-041 P1: Export PDF and PNG previews.
- FR-042 P1: Export EPS where a reliable implementation is available.
- FR-043 P2: Export DXF for supported geometry; do not claim CAD fidelity for arbitrary artwork.
- FR-044 P1: Provide Illustrator/Affinity-compatible SVG/PDF handoff.
- FR-045 P1: Validate exported files and report unsupported features.
- FR-046 P2: Native `.ai` or `.afdesign` export is not promised unless official, documented formats/APIs become available. Use SVG/PDF interchange.

### AI and models
- FR-050 P0: Model Provider Manager supports local endpoints and optional remote APIs.
- FR-051 P0: Model Center runs after installation and downloads models only after explicit user action.
- FR-052 P0: Show model size, license, source, checksum, hardware requirements and disk estimate before download.
- FR-053 P0: Support cancel, resume, verify, remove and update model operations.
- FR-054 P0: Model routing is capability-based, not hardcoded to one model name.
- FR-055 P1: Detect existing Ollama/LM Studio/local OpenAI-compatible endpoints.
- FR-056 P1: Allow direct managed runtimes for selected specialist models.
- FR-057 P0: Validate all model outputs against schemas and geometry constraints.

### Learning
- FR-060 P0: Local correction history can be stored independently of training.
- FR-061 P0: Local personalization and model fine-tuning are separate features.
- FR-062 P0: Community contribution is a separate opt-in.
- FR-063 P0: Show exact data categories that will be uploaded.
- FR-064 P1: Export a user-owned dataset in a documented format.
- FR-065 P2: Train LoRA/adapters for compatible models when hardware and sample thresholds permit.
- FR-066 P1: Benchmark a candidate adapter before activation and support rollback.

### Design manual
- FR-070 P1: Generate brand manual from approved project data.
- FR-071 P1: Include logo construction, safe area, minimum size, variants, color palette and typography.
- FR-072 P1: Mark inferred values separately from user-confirmed values.
- FR-073 P1: Export PDF and HTML; Markdown/PPTX are later options.
- FR-074 P1: Let user edit copy, layout and examples before final export.

### Desktop and settings
- FR-080 P0: Windows, Linux and macOS desktop builds.
- FR-081 P0: First-run setup wizard and hardware detection.
- FR-082 P0: User-selectable model/data/cache locations.
- FR-083 P0: Local-only mode that disables remote services.
- FR-084 P0: App update mechanism with signature verification.
- FR-085 P1: Optional crash diagnostics with explicit consent.

## Non-functional requirements

- NFR-001: Core editing and geometry functions must work without internet.
- NFR-002: No model weights are included in the default installer.
- NFR-003: All long-running operations must be cancellable and report progress.
- NFR-004: Do not block the UI during inference or vector optimization.
- NFR-005: Project save operations must be atomic or recoverable.
- NFR-006: Use deterministic algorithms where possible; record model and engine versions.
- NFR-007: Support x86_64 Windows/Linux and Apple Silicon macOS at launch; assess Intel macOS and Linux ARM as separate targets.
- NFR-008: Accessibility: keyboard navigation, readable contrast, scalable UI.
- NFR-009: No telemetry by default beyond strictly necessary update checks; make diagnostics opt-in.
- NFR-010: Every downloadable model has provenance, license metadata and integrity verification.

## Release acceptance gates

P0 requirements must pass on all supported platform CI runners before a public stable release. A feature that is not supported on one platform must be clearly marked rather than silently failing.
