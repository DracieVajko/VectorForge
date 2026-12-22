# Cross-Module Tests

This directory is reserved for cross-module test assets. The executable test
suites currently live with the code they cover:

| Suite | Location | Command |
|---|---|---|
| Python unit/API tests (608 passed, 3 skipped) | `backend/tests/` | `cd backend && ../backend/.venv/Scripts/python -m pytest -q` |
| Rust geometry/SVG/CLI tests (74 passed) | `native/` crates | `cd native && cargo test --offline --locked` |
| Desktop UI tests (46 passed, 13 files) | `apps/desktop/src/**/*.test.ts(x)` | `cd apps/desktop && npm test` |
| Full 22-suite verification gate | `scripts/debug_all.py` | `backend/.venv/Scripts/python scripts/debug_all.py` |
| Sample corpus and generated outputs | `testdata/` | `testdata/samples/README.md` |

Backend tests that need the Rust CLI are marked `requires_cli` and skipped
centrally by `backend/tests/conftest.py` when `native/target/debug/vectorforge`
has not been built. Verification scripts are indexed in
[`scripts/README.md`](../scripts/README.md).
