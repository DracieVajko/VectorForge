"""FastAPI application factory.

The sidecar is a local process managed by the Tauri shell. It binds to
loopback and authenticates every ``/api`` request with a per-session bearer
token (docs/14 section 3, docs/15 section 1).
"""

from __future__ import annotations

import hmac
import json
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.core.config import SidecarConfig
from app.core.projects import (
    InvalidProjectIdError,
    ProjectError,
    ProjectNotFoundError,
    ProjectStore,
)
from app.core.registry import registry
from app.core.workflow import WorkflowValidationError, parse_workflow
from app.formats.document import DocumentError, ProjectDocument
from app.models.catalog import CatalogError, ModelCatalog, load_catalog
from app.models.hardware import compatible_models, detect_hardware
from app.models.manager import ModelError, ModelManager
from app.providers.routing import RoutingError, RoutingTable


def _load_catalog(config: SidecarConfig) -> ModelCatalog:
    if config.catalog_path and Path(config.catalog_path).exists():
        try:
            return load_catalog(config.catalog_path)
        except CatalogError:
            return ModelCatalog()
    return ModelCatalog()


def _load_routing(config: SidecarConfig) -> RoutingTable:
    if config.routing_path and Path(config.routing_path).exists():
        try:
            data = json.loads(Path(config.routing_path).read_text(encoding="utf-8"))
            return RoutingTable.from_config(data)
        except (json.JSONDecodeError, RoutingError):
            return RoutingTable(routes={})
    return RoutingTable(routes={})


def create_app(config: SidecarConfig | None = None) -> FastAPI:
    config = config or SidecarConfig.from_env()
    app = FastAPI(
        title="VectorForge Sidecar",
        version=__version__,
        description="Local orchestration API for VectorForge engines and providers.",
    )
    app.state.config = config
    app.state.catalog = _load_catalog(config)
    app.state.model_manager = ModelManager(config.resolved_models_dir, app.state.catalog)
    app.state.routing = _load_routing(config)
    app.state.project_store = ProjectStore(config.resolved_projects_dir)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def require_session_token(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            header = request.headers.get("authorization", "")
            scheme, _, token = header.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                token, config.session_token
            ):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "invalid or missing session token"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Unauthenticated liveness probe (no project data is exposed)."""
        return {"status": "ok", "service": "vectorforge-sidecar", "version": __version__}

    @app.get("/api/v1/engines")
    def list_engines() -> dict[str, list[dict]]:
        return {"engines": registry.list()}

    @app.get("/api/v1/hardware")
    def hardware(request: Request) -> dict:
        profile = detect_hardware(request.app.state.config.resolved_models_dir)
        data = asdict(profile)
        data["max_vram_gb"] = profile.max_vram_gb
        return data

    @app.get("/api/v1/models")
    def models(request: Request) -> dict:
        catalog: ModelCatalog = request.app.state.catalog
        manager: ModelManager = request.app.state.model_manager
        profile = detect_hardware(request.app.state.config.resolved_models_dir)
        try:
            installed = manager.list_installed()
            installed_error = None
        except ModelError as exc:
            installed, installed_error = [], str(exc)
        return {
            "available": [m.to_dict() for m in catalog.models],
            "compatible": [m.id for m in compatible_models(catalog.models, profile)],
            "installed": [
                {
                    "id": m.id,
                    "path": str(m.path),
                    "sha256": m.sha256,
                    "size_bytes": m.size_bytes,
                    "installed_at": m.installed_at,
                }
                for m in installed
            ],
            "installed_error": installed_error,
        }

    @app.get("/api/v1/providers")
    def providers(request: Request) -> dict:
        routing: RoutingTable = request.app.state.routing
        return {
            "routes": [
                {
                    "capability": route.capability,
                    "primary": route.primary,
                    "fallback": route.fallback,
                    "require_user_approval": route.require_user_approval,
                }
                for route in routing.routes.values()
            ],
            "disabled": sorted(routing.disabled_providers),
        }

    @app.post("/api/v1/workflows/validate")
    def validate_workflow(definition: dict) -> dict:
        try:
            workflow = parse_workflow(definition)
        except WorkflowValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "valid": True,
            "id": workflow.id,
            "mode": workflow.mode,
            "order": workflow.topological_order(),
        }

    # -- projects ------------------------------------------------------

    def _store(request: Request) -> ProjectStore:
        return request.app.state.project_store

    @app.get("/api/v1/projects")
    def list_projects(request: Request) -> dict:
        projects = _store(request).list()
        return {
            "projects": [
                {
                    "project_id": p.project_id,
                    "name": p.name,
                    "updated_at": p.updated_at,
                    "object_count": p.object_count,
                }
                for p in projects
            ]
        }

    @app.post("/api/v1/projects", status_code=201)
    def create_project(request: Request, payload: dict | None = None) -> dict:
        name = str((payload or {}).get("name", ""))
        document = _store(request).create(name=name)
        return {"project_id": document.project_id, "name": document.name}

    @app.get("/api/v1/projects/{project_id}")
    def get_project(project_id: str, request: Request) -> dict:
        try:
            return _store(request).load(project_id).to_dict()
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail="project not found") from exc
        except ProjectError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.put("/api/v1/projects/{project_id}")
    def save_project(project_id: str, document: dict, request: Request) -> dict:
        try:
            parsed = ProjectDocument.from_dict(document)
        except DocumentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if parsed.project_id != project_id:
            raise HTTPException(
                status_code=422,
                detail="project_id in the body does not match the URL",
            )
        try:
            path = _store(request).save(parsed)
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"saved": True, "path": str(path)}

    @app.delete("/api/v1/projects/{project_id}", status_code=204)
    def delete_project(project_id: str, request: Request) -> None:
        try:
            _store(request).delete(project_id)
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail="project not found") from exc

    return app


app = create_app()
