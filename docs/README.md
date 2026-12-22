# VectorForge — Project Documentation

**Project type:** Cross-platform native desktop application  
**Platforms:** Windows 10/11, Linux, macOS (Intel and Apple Silicon where dependencies permit)  
**Product:** AI-assisted raster-to-vector reconstruction, vector editing, design refinement and brand-guideline generation  
**Architecture:** Local-first hybrid desktop architecture  
**Status:** Implemented application; the numbered documents remain the design reference, and implemented behaviour is tracked in [`RECONSTRUCTION_RULES.md`](RECONSTRUCTION_RULES.md), [`ENGINE_COMPARISON.md`](ENGINE_COMPARISON.md) and [`INSTALL.md`](INSTALL.md)

## What VectorForge is

VectorForge is not intended to be a basic image tracer. It is a desktop design-reconstruction system that analyses raster or generated artwork, infers its objects and geometric intent, reconstructs editable vector geometry, lets users correct the AI through an interactive annotation interface, and can generate a brand/design manual from the approved vector document.

The application must support:
- Fully automatic processing.
- Guided processing with user approval at selected stages.
- Adaptive processing that asks only when uncertainty or impact warrants it.
- Local inference and local project storage by default.
- Optional cloud providers and optional community dataset contribution.
- A post-install model manager: model weights are downloaded only after the application has been installed and the user chooses models.
- Native desktop installers and updates for Windows, Linux and macOS.

## Documentation map

| File | Purpose |
|---|---|
| `01_PRODUCT_BRIEF.md` | Vision, goals, users, use cases, product boundaries |
| `02_REQUIREMENTS.md` | Functional and non-functional requirements |
| `03_UX_AND_WORKFLOWS.md` | Modes, screens, interaction and annotation |
| `04_SYSTEM_ARCHITECTURE.md` | Components, services, data flow and deployment |
| `05_TECH_STACK.md` | Selected stack and alternatives |
| `06_AI_MODEL_CATALOG.md` | Model families, responsibilities, download strategy |
| `07_VECTOR_GEOMETRY_ENGINE.md` | Reconstruction algorithms and geometry constraints |
| `08_PROJECT_FORMAT_AND_DATA_SCHEMA.md` | VFD project format and core data model |
| `09_LEARNING_AND_DATA_GOVERNANCE.md` | Personal learning, training and community data |
| `10_BRAND_MANUAL_GENERATOR.md` | Automated design/brand guidelines |
| `11_DESKTOP_INSTALLERS_AND_RELEASES.md` | Windows/Linux/macOS packaging and distribution |
| `12_TESTING_AND_BENCHMARKS.md` | Quality metrics, test strategy and acceptance gates |
| `13_IMPLEMENTATION_ROADMAP.md` | Phased build plan and milestones |
| `14_SECURITY_PRIVACY_AND_LICENSING.md` | Threat model, privacy and license controls |
| `15_API_AND_PLUGIN_CONTRACTS.md` | Internal API boundaries and provider contracts |
| `16_DECISIONS_AND_OPEN_QUESTIONS.md` | Architecture decisions, assumptions and unresolved questions |
| `17_AGENT_IMPLEMENTATION_GUIDE.md` | Instructions for coding agents and contributors |
| `EXPORT_FORMATS.md` | SVG/PDF/EPS export profiles and colour-mode semantics |
| `RECONSTRUCTION_RULES.md` | Implemented inference rules, tolerances and their regression tests |
| [`UI_SHOWCASE.md`](UI_SHOWCASE.md) | Screenshots and documentation for every UI surface and output format |
| [`INSTALL.md`](INSTALL.md) | Installer notes, first launch, source checkout and troubleshooting |

Component guides: [desktop UI](../apps/desktop/README.md) ·
[backend sidecar](../backend/README.md) · [native core](../native/README.md) ·
[shared contracts](../shared/README.md) · [scripts](../scripts/README.md) ·
[packaging](../packaging/README.md).

## Key architectural decisions

1. **Desktop-first, not browser-first.** Use Tauri 2 as the native desktop shell. The UI is bundled into the application; users launch an installed application, not a hosted website.
2. **Local-first.** Projects, source images, annotations and personal learning data remain local unless the user explicitly enables a remote feature.
3. **Model weights are not bundled.** The installer contains the application runtime and essential code, but no large AI model weights. A first-run Model Center detects hardware and offers optional downloads.
4. **Hybrid engine.** Deterministic image processing and geometry algorithms do the exact work; AI proposes interpretations, object relationships and design intent. AI output is always validated.
5. **Internal project format.** `.vfd` stores editable geometry, original assets, annotations, constraints, history and provenance. SVG remains a first-class export/interchange format.
6. **No automatic community upload.** Local storage, personal learning and community contribution are three independent opt-ins.
7. **Cross-platform build matrix.** Build and test each target on its native CI runner where required, then sign/notarize release artifacts.

## Implementation status

The design documents `01`–`17` remain the reference specification; the working
application lives in `apps/desktop/`, `backend/` and `native/`. Compiled
installers (Windows `.exe`/`.msi`, macOS `.dmg`, Linux `.AppImage`/`.deb`/`.rpm`)
are built by CI on native runners and uploaded as artifacts, not committed to
source control. No model weights or trained models are bundled. The installer
architecture and release pipeline are specified in
[`11_DESKTOP_INSTALLERS_AND_RELEASES.md`](11_DESKTOP_INSTALLERS_AND_RELEASES.md)
and current CI steps in [`packaging/README.md`](../packaging/README.md).
