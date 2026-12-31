"""FastAPI application factory.

The sidecar is a local process managed by the Tauri shell. It binds to
loopback and authenticates every ``/api`` request with a per-session bearer
token (docs/14 section 3, docs/15 section 1). The HTTP contract is typed with
pydantic schemas (app/api/schemas.py) and published as OpenAPI.

This module is the composition root only: it builds the app, installs the
auth/CORS middleware and registers the route groups from ``app/api``.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.convert_routes import register_convert_routes
from app.api.dataset_routes import register_dataset_routes
from app.api.errors import register_error_handler
from app.api.guards import BodyLimit, LocalRequestGuard
from app.api.image_jobs import register_image_engine, register_image_jobs
from app.api.job_routes import register_job_routes
from app.api.ocr_routes import register_ocr_routes
from app.api.project_routes import register_project_routes
from app.api.reconstruct_routes import register_reconstruct_routes
from app.api.scene_routes import register_scene_routes
from app.api.settings_routes import register_settings_routes
from app.api.system_routes import register_system_routes
from app.api.temp_routes import register_temp_routes
from app.config import SidecarConfig
from app.core.registry import EngineRegistry
from app.datasets.store import DatasetStore
from app.engines.builtin import register_builtin_engines
from app.jobs.manager import JobManager
from app.logs import configure_logging, prune_logs
from app.models.catalog import CatalogError, ModelCatalog, load_catalog
from app.models.manager import ModelManager
from app.net import set_offline_policy
from app.projects.store import ProjectStore
from app.providers.routing import RoutingError, RoutingTable
from app.settings import SETTINGS_FILE, SettingsStore
from app.tempclean import purge_stale

logger = logging.getLogger(__name__)

# A base64 image body of 32 MB decodes to at most 24 MB of pixels; larger
# requests are rejected before base64 decoding or Pillow allocation.
MAX_REQUEST_BYTES = 32 * 1024 * 1024
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def _load_catalog(config: SidecarConfig, warnings: list[str]) -> ModelCatalog:
    if not config.catalog_path:
        return ModelCatalog()
    try:
        return load_catalog(config.catalog_path)
    except CatalogError as exc:
        warnings.append(f"model catalog ignored: {exc}")
        return ModelCatalog()


def _load_routing(config: SidecarConfig, warnings: list[str]) -> RoutingTable:
    if not config.routing_path:
        return RoutingTable(routes={})
    try:
        data = json.loads(Path(config.routing_path).read_text(encoding="utf-8"))
        return RoutingTable.from_config(data)
    except (OSError, json.JSONDecodeError, RoutingError) as exc:
        warnings.append(f"routing config ignored: {exc}")
        return RoutingTable(routes={})


def create_app(
    config: SidecarConfig | None = None,
    *,
    engine_registry: EngineRegistry | None = None,
) -> FastAPI:
    config = config or SidecarConfig.from_env()
    # Interactive docs are a development aid only: disabled in the shipped
    # sidecar, enabled explicitly with VECTORFORGE_DEV_DOCS=1 (loopback only).
    dev_docs = os.environ.get("VECTORFORGE_DEV_DOCS") == "1"
    app = FastAPI(
        title="VectorForge Sidecar",
        version=__version__,
        description="Local orchestration API for VectorForge engines and providers.",
        docs_url="/docs" if dev_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if dev_docs else None,
    )
    data_dir = Path(config.resolved_data_dir)
    settings = SettingsStore(data_dir / SETTINGS_FILE)
    set_offline_policy(lambda: settings.engine.offline)
    configure_logging(data_dir / "logs")
    prune_logs(data_dir / "logs", settings.engine.log_retention_days)
    temp_folders = {
        "data_dir": data_dir,
        "temp_dir": Path(config.resolved_temp_dir),
        "models_dir": Path(config.resolved_models_dir),
    }
    purge_stale(**temp_folders)

    config_warnings: list[str] = []
    catalog = _load_catalog(config, config_warnings)
    model_manager = ModelManager(config.resolved_models_dir, catalog)
    routing = _load_routing(config, config_warnings)
    project_store = ProjectStore(config.resolved_projects_dir)
    # One registry per app instance: the routes and the job manager share it,
    # and nothing is stored in a process-global. Tests can pass their own.
    engines = engine_registry or EngineRegistry()
    register_builtin_engines(engines)
    register_image_engine(engines, config.resolved_jobs_dir, lambda: settings.engine)
    job_manager = JobManager(
        config.resolved_jobs_dir,
        engines.engines(),
        max_workers=max(config.job_workers, settings.engine.parallel_jobs),
    )
    dataset_store = DatasetStore(config.resolved_datasets_dir)

    def apply_settings() -> None:
        job_manager.set_max_workers(max(config.job_workers, settings.engine.parallel_jobs))
        prune_logs(data_dir / "logs", settings.engine.log_retention_days)

    register_error_handler(app)
    # Innermost guard: an unauthenticated request is refused before its body
    # is read at all.
    app.add_middleware(BodyLimit, limit=MAX_REQUEST_BYTES)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        """Optional request log: method, path, result and time - no contents."""
        started = time.perf_counter()
        response = await call_next(request)
        if settings.engine.request_log:
            logger.info(
                "%s %s -> %d (%.0f ms)",
                request.method,
                request.url.path,
                response.status_code,
                (time.perf_counter() - started) * 1000,
            )
        return response

    @app.middleware("http")
    async def require_session_token(request: Request, call_next):
        # CORS preflights never carry credentials; let CORS answer them.
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        # /health is the liveness probe. Dev docs (never shipped) are the
        # only other exception, and only when explicitly enabled.
        public = path == "/health" or (dev_docs and path in ("/docs", "/openapi.json"))
        if not public:
            header = request.headers.get("authorization", "")
            scheme, _, token = header.partition(" ")
            # Compare bytes: compare_digest raises TypeError for non-ASCII
            # str tokens, which would turn a bad header into a 500.
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                token.encode("utf-8", "replace"), config.session_token.encode("utf-8")
            ):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "invalid or missing session token", "code": "unauthorized"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

    app.add_middleware(
        LocalRequestGuard,
        hosts=None if config.lan_mode else ALLOWED_HOSTS,
        origins=frozenset(config.cors_origins),
    )

    # Registered after the auth middleware so CORS is the outermost layer:
    # preflights are handled before auth and even 401 responses carry CORS
    # headers, so the browser UI can read them.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_system_routes(
        app,
        config=config,
        catalog=catalog,
        model_manager=model_manager,
        routing=routing,
        config_warnings=config_warnings,
        engine_registry=engines,
    )
    register_settings_routes(app, settings, data_dir, apply_settings)
    register_reconstruct_routes(app, lambda: settings.engine)
    register_ocr_routes(app, lambda: settings.engine)
    register_convert_routes(app)
    register_project_routes(app, project_store)
    register_scene_routes(app, project_store)
    register_image_jobs(app, job_manager, lambda: settings.engine)
    register_job_routes(app, job_manager)
    register_dataset_routes(app, dataset_store)
    register_temp_routes(app, temp_folders, lambda: job_manager.busy())
    app.router.on_shutdown.append(job_manager.shutdown)
    return app
