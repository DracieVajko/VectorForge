# 17 — Coding Agent and Contributor Implementation Guide

## Mission

Implement VectorForge according to this specification. Prefer small, testable milestones. Do not build speculative features before the core vector reconstruction quality is proven.

## Rules

1. Read the full documentation before changing architecture.
2. Treat `16_DECISIONS_AND_OPEN_QUESTIONS.md` as the current decision register.
3. Do not silently change platform scope or remove local-first guarantees.
4. Do not bundle model weights in installers.
5. Do not claim native `.ai` or `.afdesign` export unless implemented through a documented and legally permitted mechanism.
6. Do not pass unvalidated model output to geometry code.
7. Preserve original assets and project history.
8. Keep user data outside application installation directories.
9. Add tests for every geometry and serialization change.
10. Record actual test commands and results; never claim tests that were not run.
11. Pin model revisions and record licenses.
12. Keep third-party skills or reference materials linked to their original sources where redistribution is not permitted.

## Required repository hygiene

- `README.md` with build/run instructions.
- `ARCHITECTURE.md` summarizing module boundaries.
- `CONTRIBUTING.md`.
- `SECURITY.md`.
- `LICENSE` selected after ownership and dependency review.
- `CHANGELOG.md`.
- `docs/` containing this specification.
- CI for formatting, linting, unit tests and platform builds.
- Dependency lockfiles.
- SBOM/release manifest for release artifacts.

## First implementation task

Phase 0 only:
- Scaffold monorepo.
- Create minimal Tauri desktop shell.
- Create Python worker sidecar with health endpoint/IPC.
- Build on Windows, Linux and macOS.
- Verify app launch without Python or Node installed on target machine.
- Verify no model weights are included.
- Add a sample SVG import/render/export test.
- Add a minimal VFD archive round-trip test.

Do not start SAM, Qwen, model downloads, community training or brand manual until the Phase 0 exit gate is met.

## Definition of done

A task is done only when:
- Code is implemented.
- Tests are added and pass.
- Docs are updated.
- Errors and limitations are reported.
- Cross-platform impact is assessed.
- No unsupported claim is made about model quality, licensing or export compatibility.
