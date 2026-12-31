# VectorForge Backend (Sidecar)

Python sidecar for VectorForge: a **FastAPI** local orchestration service
that wraps the reconstruction engines, project/job/dataset/model stores and
export formats. It is started by the Tauri
shell on a free loopback port with a per-session bearer token, or manually
during development.

## Requirements

- Python **3.12+** (`backend/pyproject.toml`, `requires-python = ">=3.12"`)
- Optional: **Tesseract** for OCR; the native `vectorforge` CLI for tracing
  (`cargo build -p vectorforge-cli` in `native/`)

## Install

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

# Reproducible install pinned to requirements.lock:
pip install -c requirements.lock -e ".[dev]"
```

Regenerate the lock with `backend/.venv/Scripts/python scripts/tools/lock_backend_requirements.py`
from the repository root. Add `.[packaging]` to install PyInstaller when
building the frozen sidecar (`backend/vectorforge-sidecar.spec`).

## Run

```bash
# from backend/ with the virtualenv active (development token example)
set VECTORFORGE_SESSION_TOKEN=dev-token-change-me-0123456789   # PowerShell: $env:...
uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8765
```

The app factory lives in `app.main:create_app`; there is no import-time app
instance. In the installed app, `backend/sidecar_entry.py` (frozen with
PyInstaller) reads the port and token from the environment.

| Environment variable | Purpose |
|---|---|
| `VECTORFORGE_HOST` / `VECTORFORGE_PORT` | Bind address (loopback only unless LAN mode is explicitly enabled) |
| `VECTORFORGE_SESSION_TOKEN` | Bearer token for `/api/*`; must be ≥ 16 chars |
| `VECTORFORGE_USER_DATA_DIR` | One folder for everything the engine stores |
| `VECTORFORGE_MODELS_DIR` | Model store (default: per-user data dir) |
| `VECTORFORGE_MODEL_CATALOG` | Catalog JSON; empty means no downloadable models |
| `VECTORFORGE_ROUTING_CONFIG` | Optional provider routing table |
| `VECTORFORGE_PROJECTS_DIR` / `VECTORFORGE_JOBS_DIR` / `VECTORFORGE_DATASETS_DIR` | Override data stores (useful for tests/demos) |
| `VECTORFORGE_JOB_WORKERS` | Job manager worker count (default `1`) |
| `VECTORFORGE_LAN_MODE` / `VECTORFORGE_ALLOW_INSECURE_LAN` | Explicit opt-in LAN exposure (plaintext LAN requires both) |
| `VECTORFORGE_DEV_DOCS=1` | Enable `/docs` and `/openapi.json` on loopback for development |
| `VECTORFORGE_CLI` | Path to the native `vectorforge` geometry CLI |

Only `/health` is unauthenticated. `/api/*` requires
`Authorization: Bearer <token>`; CORS is restricted to the desktop origins
(`localhost:1420`, `127.0.0.1:1420`, `tauri://localhost`,
`http://tauri.localhost`, `https://tauri.localhost`), and requests with a
foreign `Host` or `Origin` get 403.

## API overview

| Area | Routes |
|---|---|
| System | `GET /health`, `GET /api/v1/engines`, `GET /api/v1/hardware`, `GET/POST/DELETE /api/v1/models…`, `GET /api/v1/providers`, `POST /api/v1/workflows/validate` |
| Settings | `GET/PUT /api/v1/settings` (offline mode, logs, text recognition, jobs) |
| Reconstruct / OCR | `POST /api/v1/reconstruct`, `POST /api/v1/ocr`, `POST /api/v1/jobs/image` |
| One-off export | `POST /api/v1/export` |
| Projects / export | `GET/POST/PUT/DELETE /api/v1/projects…`, `GET /api/v1/projects/{id}/export/{fmt}`, `GET /api/v1/export/formats` |
| Jobs | `GET/POST /api/v1/jobs`, `GET/DELETE /api/v1/jobs/{id}`, cancel/approve/resume, event list and SSE stream |
| Datasets | `GET/POST/DELETE /api/v1/datasets…`, add/delete samples, JSONL export, training bundle generation |

`POST /api/v1/ocr` rejects client-supplied font paths outside the installed
system font set. XML parsing in SVG/manual/region/colour-trace paths uses
`defusedxml` with DTD, entities and external references forbidden. Request
bodies are capped at 32 MB. Details are in
[`docs/14_SECURITY_PRIVACY_AND_LICENSING.md`](../docs/14_SECURITY_PRIVACY_AND_LICENSING.md)
and [`SECURITY_AUDIT_REPORT.md`](../docs/SECURITY_AUDIT_REPORT.md).

## Project layout

| Path | Role |
|---|---|
| `app/main.py` | `create_app()`, middleware, route registration |
| `app/config.py`, `app/paths.py` | Environment configuration and per-user data paths |
| `app/api/` | Pydantic schemas and FastAPI route modules |
| `app/engines/` | Contour, colour trace, mono reconstruction, OCR, typography, curved text, centerlines, native CLI bridge |
| `app/export/` | SVG/PDF/EPS writers and explicit `export_document()` boundary |
| `app/formats/` | VFD documents, parsing/sanitising, transforms, paths |
| `app/core/` | Engine registry and workflow orchestration contracts |
| `app/jobs/` | Persistent job manager (`JobManager`) |
| `app/projects/`, `app/datasets/`, `app/models/` | Atomic local stores, training bundle writer, catalog/hardware/model manager |
| `app/providers/` | OpenAI-compatible provider and routing table |
| `tests/` | pytest suites  |

## Tests and checks

Run from `backend/` with `../backend/.venv/Scripts/python` on Windows or the
activated venv:

```bash
python -m ruff check . ../scripts
python -m mypy                 # type check
python -m pytest -q            # needs the native CLI, otherwise its tests are skipped
```

The full cross-language gate is run from the repo root:
`backend/.venv/Scripts/python scripts/debug_all.py` (22 suites, ~6 min).
The `requires_cli` pytest marker is centrally skipped when the native CLI has
not been built (`cd native && cargo build -p vectorforge-cli`).

Related: [root README](../README.md) · [install guide](../docs/INSTALL.md)
