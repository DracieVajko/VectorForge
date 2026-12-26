# 12 — Testing and Benchmarking

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Test layers

- Unit: geometry primitives, schema validation, color conversion, project serialization.
- Property-based: geometric transforms, SVG round trips, constraints.
- Integration: vision → annotation → geometry → validation → export.
- Golden tests: fixed source images and expected geometry/metrics.
- UI tests: selection, grouping, undo, zoom, panels and dialogs.
- Platform tests: install, update, launch, file associations and paths.
- Performance tests: CPU/GPU memory, latency and large projects.
- Security tests: malformed VFD archives, path traversal, untrusted SVG and model manifests.

## 2. Benchmark dataset

Create a legally usable, versioned dataset with:
- Simple geometric logos.
- Organic marks.
- Monochrome icons.
- Multi-color logos.
- Text-heavy marks.
- Complex layered marks.
- Infographics.
- Technical diagrams.
- Low-resolution and compressed inputs.
- Intentional asymmetry examples.
- Examples where symmetry would be a wrong correction.

Each sample should have ground truth or expert-approved reference where possible.

## 3. Metrics

- Boundary IoU.
- Chamfer distance.
- Shape similarity.
- Primitive-fit residual.
- Symmetry error.
- Topology preservation.
- Number of components and holes.
- Node count and curve smoothness.
- Text OCR accuracy.
- Editability score.
- Human correction rate.
- Time to first useful result.
- Total processing time.
- Peak RAM/VRAM.
- Failure and recovery rate.

## 4. Human correction rate

Track how many AI proposals are:
- Accepted unchanged.
- Accepted after adjustment.
- Rejected.
- Replaced manually.

Segment results by task, model, profile and difficulty. Do not optimize the overall average at the expense of a critical category.

## 5. Baselines

Compare:
- VTracer/Potrace output.
- Conventional contour-to-path pipeline.
- VectorForge geometry engine without AI.
- Full VectorForge AI-assisted pipeline.
- Human reference where available.

The product must demonstrate improvement over basic tracing in editability and geometric coherence, not just visual similarity.

## 6. Acceptance gates

Before stable release:
- No data loss in project save/reopen tests.
- No critical topology corruption in benchmark set.
- SVG passes XML parsing and renders in supported editors.
- User-locked constraints are never silently violated.
- Every model result records provenance.
- Offline core workflow works.
- All installer targets pass smoke tests.

## 7. Regression management

Every model, prompt, engine or dependency update runs the fixed benchmark suite. Keep model versions pinned and preserve prior known-good configurations. Do not silently promote a new model because it has a newer version number.
