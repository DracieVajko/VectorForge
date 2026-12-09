"""Health, engine, hardware, model, provider and workflow routes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException

from app import __version__
from app.api.schemas import (
    EngineInfo,
    EnginesResponse,
    HardwareResponse,
    HealthResponse,
    ModelsResponse,
    ProviderRouteOut,
    ProvidersResponse,
    WorkflowValidationResponse,
)
from app.core.config import SidecarConfig
from app.core.registry import registry
from app.core.workflow import WorkflowValidationError, parse_workflow
from app.models.catalog import ModelCatalog
from app.models.hardware import compatible_models, detect_hardware
from app.models.manager import ModelError, ModelManager
from app.providers.routing import RoutingTable


def register_system_routes(
    app: FastAPI,
    *,
    config: SidecarConfig,
    catalog: ModelCatalog,
    model_manager: ModelManager,
    routing: RoutingTable,
    config_warnings: list[str],
) -> None:
    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        """Unauthenticated liveness probe (no project data is exposed)."""
        return HealthResponse(
            status="ok", service="vectorforge-sidecar", version=__version__
        )

    @app.get("/api/v1/engines", response_model=EnginesResponse)
    def list_engines() -> EnginesResponse:
        return EnginesResponse(engines=[EngineInfo(**entry) for entry in registry.list()])

    @app.get("/api/v1/hardware", response_model=HardwareResponse)
    def hardware() -> HardwareResponse:
        profile = detect_hardware(config.resolved_models_dir)
        data = asdict(profile)
        data["max_vram_gb"] = profile.max_vram_gb
        return HardwareResponse(**data)

    @app.get("/api/v1/models", response_model=ModelsResponse)
    def models() -> ModelsResponse:
        profile = detect_hardware(config.resolved_models_dir)
        try:
            installed = model_manager.list_installed()
            installed_error = None
        except ModelError as exc:
            installed, installed_error = [], str(exc)
        return ModelsResponse(
            available=[m.to_dict() for m in catalog.models],
            compatible=[m.id for m in compatible_models(catalog.models, profile)],
            installed=[
                {
                    "id": m.id,
                    "path": str(m.path),
                    "sha256": m.sha256,
                    "size_bytes": m.size_bytes,
                    "installed_at": m.installed_at,
                }
                for m in installed
            ],
            installed_error=installed_error,
            warnings=config_warnings,
        )

    @app.get("/api/v1/providers", response_model=ProvidersResponse)
    def providers() -> ProvidersResponse:
        return ProvidersResponse(
            routes=[
                ProviderRouteOut(
                    capability=route.capability,
                    primary=route.primary,
                    fallback=route.fallback,
                    require_user_approval=route.require_user_approval,
                )
                for route in routing.routes.values()
            ],
            disabled=sorted(routing.disabled_providers),
            warnings=config_warnings,
        )

    @app.post("/api/v1/workflows/validate", response_model=WorkflowValidationResponse)
    def validate_workflow(definition: dict[str, Any]) -> WorkflowValidationResponse:
        """The body is validated by the workflow domain parser, not by a model."""
        try:
            workflow = parse_workflow(definition)
        except WorkflowValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return WorkflowValidationResponse(
            valid=True,
            id=workflow.id,
            mode=workflow.mode,
            order=workflow.topological_order(),
        )
