# 13 — Implementation Roadmap

## Phase 0 — Repository and technical spikes

Deliver:
- Monorepo structure.
- Architecture decisions and coding standards.
- Tauri 2 hello-world builds on Windows/Linux/macOS.
- Python sidecar prototype on all target platforms.
- SVG import/render/export spike.
- VFD archive prototype.
- Dependency and model license inventory.

Exit gate: installable empty desktop shell launches on all target OS builds.

## Phase 1 — Non-AI vector core

Deliver:
- Import PNG/JPG/WebP.
- Preprocessing.
- VTracer/Potrace integration.
- Contour and primitive detection.
- Bézier fitting.
- Basic geometry constraints.
- SVG export.
- Project save/reopen.
- Basic editor and before/after view.

Exit gate: meaningful editable SVG output and reproducible benchmark.

## Phase 2 — Annotation and vision

Deliver:
- Object proposals.
- SAM-family segmentation integration.
- OCR integration.
- Click/box annotation.
- Object tree and groups.
- Relationship graph.
- Manual mask correction.

Exit gate: user can correct the segmentation and object hierarchy.

## Phase 3 — AI reasoning and routing

Deliver:
- Model Center.
- Hardware detection.
- Provider adapters.
- Structured scene analysis.
- Schema validation.
- Adaptive questions.
- Model provenance.

Exit gate: at least one supported local VLM workflow and robust fallback without it.

## Phase 4 — Refinement and quality

Deliver:
- Preserve/Refine/Redesign.
- Constraint solver.
- Topology validator.
- Quality report.
- Human correction metrics.
- Versioning and undo/redo.

Exit gate: measurable benchmark improvement over simple tracing in target categories.

## Phase 5 — Personal learning

Deliver:
- Local correction history.
- Preference profiles.
- Dataset export.
- Consent UI.
- Training experiment framework.
- Adapter benchmark and rollback.

Exit gate: local personalization works without remote upload; training is opt-in and measurable.

## Phase 6 — Brand manual

Deliver:
- Geometry-derived construction grid.
- Clear-space proposals.
- Color and typography extraction.
- Manual editor.
- PDF and HTML output.

Exit gate: all generated claims are labelled by source and can be edited.

## Phase 7 — Cloud/community

Deliver:
- Optional account/authentication.
- Dataset contribution review.
- Object storage and metadata.
- Dataset versioning.
- Curator workflow.
- Community training pipeline and model registry.

Exit gate: explicit consent, audit trail, rights declarations and secure deletion workflow.

## Phase 8 — Production release

Deliver:
- Signed installers.
- Update channels.
- SBOM and license notices.
- Crash recovery.
- Platform compatibility matrix.
- Documentation and onboarding.
- Stable benchmark report.

## Suggested development order

Do not build the community server, fine-tuning UI or full brand manual before the vector engine is proven. The main technical risk is reconstruction quality. Validate that first.
