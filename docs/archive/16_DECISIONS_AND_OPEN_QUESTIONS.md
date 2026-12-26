# 16 — Architecture Decisions and Open Questions

## Accepted baseline decisions

### ADR-001: Native desktop app
Use Tauri 2 desktop shell with bundled UI. The product is not a hosted web application.

### ADR-002: Cross-platform installers
Build Windows, Linux and macOS artifacts using platform-specific CI. Sign/notarize where required.

### ADR-003: Models downloaded after installation
No large AI weights in the default installer. Model Center downloads only after user choice.

### ADR-004: Local-first storage
Projects, source images and personal learning data remain local by default.

### ADR-005: Hybrid compute
Use deterministic CV/geometry for precision and AI for interpretation/proposals. AI does not directly author unvalidated geometry.

### ADR-006: SVG plus VFD
SVG is a primary interchange/export format. VFD is the editable project container.

### ADR-007: Human-in-the-loop
Autonomous, Guided and Adaptive modes are first-class.

### ADR-008: Learning consent separation
Local history, personal adaptation, local fine-tuning and community contribution are distinct settings.

### ADR-009: Geometry-derived manuals
Brand manual geometry is computed from approved vectors, not invented by a text model.

## Open questions to resolve during Phase 0

1. Tauri 2 vs Qt/PySide after a cross-platform packaging spike.
2. Python sidecar packaging tool: PyInstaller, Nuitka or embedded runtime.
3. Whether to use one worker process or multiple specialist workers.
4. Exact SVG editor strategy and node-editing implementation.
5. First segmentation model and its commercial license suitability.
6. OCR engine choice and language coverage.
7. Which model formats/backends to support directly vs through external providers.
8. Minimum OS versions and supported CPU architectures.
9. Whether Intel macOS is a launch target.
10. Whether Linux Flatpak is required for first stable release.
11. Cloud/community service hosting and operating budget.
12. Dataset license and contributor agreement.
13. Whether image generation is built-in initially or connector-only.
14. Exact native file association and project recovery behaviour.
15. Whether a future plugin SDK is public or internal first.

## Risks requiring early experiments

- Packaging Python + PyTorch/CV dependencies on macOS and Windows.
- GPU acceleration across NVIDIA, AMD, Intel and Apple Silicon.
- Tauri canvas performance with very complex SVGs.
- Recovering editable text/font information from raster input.
- Correct topology preservation in multi-layer images.
- Whether user corrections produce sufficient high-quality training labels.
