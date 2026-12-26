# Contributing

Read [`ARCHITECTURE.md`](ARCHITECTURE.md) and the [documentation index](docs/README.md) first.

## Ground rules

1. Read the related design document before changing architecture.
2. Every setting must do what it says; `apps/desktop/src/settings` has a test for it. Every text needs English and Slovak.
3. Do not silently change platform scope or remove local-first guarantees.
4. Do not bundle model weights in installers.
5. Do not claim native `.ai` or `.afdesign` export unless implemented through a documented, legally permitted mechanism.
6. Never pass unvalidated model output to geometry code.
7. Preserve original assets and project history.
8. Keep user data outside application installation directories.
9. Add tests for every geometry and serialization change.
10. Record actual test commands and results; never claim tests that were not run.
11. Pin model revisions and record licenses.

## Workflow

- One logical change per commit.
- Tests first for geometry, serialization and format changes.
- Update the relevant doc in `docs/` when behavior or architecture changes.
- Cross-platform impact must be assessed in every PR (Windows, Linux, macOS).
