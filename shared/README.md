# VectorForge Shared Contracts

Language-neutral schema examples shared between documentation, the Python
sidecar and the desktop types. Nothing here is a runtime package; the files
are the reference contracts that the application and tests mirror.

| File | Purpose |
|---|---|
| [`schemas/vfd-manifest.schema.json`](schemas/vfd-manifest.schema.json) | JSON Schema for `manifest.json` inside a `.vfd` project archive: format/version identifiers, project id, timestamps, default revision and SHA-256 entry map (see `docs/08_PROJECT_FORMAT_AND_DATA_SCHEMA.md`) |
| [`schemas/workflow.example.json`](schemas/workflow.example.json) | Example workflow definition consumed by `POST /api/v1/workflows/validate` and persisted by the job manager |

Contract ownership:

- `.vfd` archive behaviour is implemented in `backend/app/formats/vfd.py`
  and `backend/app/formats/document.py`; its tests live in `backend/tests/`.
- Workflow validation lives in `backend/app/core/workflow.py` and is exposed
  through the sidecar REST API.
- The desktop API client types are generated from the backend OpenAPI schema
  (`apps/desktop/src/services/api-types.ts`), not from these files.

When changing an example or schema here, update the corresponding docs
(`docs/08_PROJECT_FORMAT_AND_DATA_SCHEMA.md`,
`docs/15_API_AND_PLUGIN_CONTRACTS.md`) and backend tests in the same change.

Related: [root README](../README.md) · [docs index](../docs/README.md)
