"""FastAPI application factory.

The sidecar is a local process managed by the Tauri shell. It binds to
loopback and authenticates every ``/api`` request with a per-session bearer
token (docs/14 section 3, docs/15 section 1). The HTTP contract is typed with
pydantic schemas (app/api/schemas.py) and published as OpenAPI.
"""

from __future__ import annotations

import hmac
import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.schemas import (
    EngineInfo,
    EnginesResponse,
    ExportFormatsResponse,
    HardwareResponse,
    HealthResponse,
    ManualRequest,
    ModelsResponse,
    ProjectCreatedResponse,
    ProjectCreateRequest,
    ProjectDocumentOut,
    ProjectsResponse,
    ProviderRouteOut,
    ProvidersResponse,
    ReconstructRequest,
    ReconstructResponse,
    SaveProjectResponse,
    WorkflowValidationResponse,
)
from app.core.config import SidecarConfig
from app.core.projects import (
    InvalidProjectIdError,
    ProjectError,
    ProjectNotFoundError,
    ProjectStore,
)
from app.core.registry import registry
from app.core.workflow import WorkflowValidationError, parse_workflow
from app.documentation.manual import BrandManualInput, ManualError, build_manual_html
from app.engines.reconstruct import (
    ReconstructionError,
    ReconstructionOptions,
    decode_base64_image,
    reconstruct_base64,
    reconstruct_color_bytes,
)
from app.export.eps import export_eps
from app.export.pdf import PdfError, export_pdf
from app.export.svg_export import PROFILES, ExportError, export_svg
from app.formats.document import DocumentError, ProjectDocument
from app.models.catalog import CatalogError, ModelCatalog, load_catalog
from app.models.hardware import compatible_models, detect_hardware
from app.models.manager import ModelError, ModelManager
from app.providers.routing import RoutingError, RoutingTable

# Export format -> (media type, file extension).
EXPORT_FORMATS: dict[str, tuple[str, str]] = {
    "svg": ("image/svg+xml", "svg"),
    "pdf": ("application/pdf", "pdf"),
    "eps": ("application/postscript", "eps"),
}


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


def create_app(config: SidecarConfig | None = None) -> FastAPI:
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
    config_warnings: list[str] = []
    catalog = _load_catalog(config, config_warnings)
    model_manager = ModelManager(config.resolved_models_dir, catalog)
    routing = _load_routing(config, config_warnings)
    project_store = ProjectStore(config.resolved_projects_dir)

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
                    content={"detail": "invalid or missing session token"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)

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

    @app.post("/api/v1/reconstruct", response_model=ReconstructResponse)
    def reconstruct(payload: ReconstructRequest) -> ReconstructResponse:
        """Image -> vector in one call.

        ``mode="mono"`` traces one binary mask (line art, outlines).
        ``mode="color"`` quantizes into palette layers and fills each one, which
        keeps the artwork's colours and produces far fewer, cleaner shapes.
        """
        if payload.mode not in ("mono", "color"):
            raise HTTPException(
                status_code=422, detail="mode must be 'mono' or 'color'"
            )
        try:
            if payload.mode == "color":
                colour_result = reconstruct_color_bytes(
                    decode_base64_image(payload.image),
                    colors=payload.colors,
                    max_side=payload.max_side,
                    min_area_ratio=payload.min_area_ratio,
                    simplify_tolerance=payload.simplify_tolerance,
                    merge_distance=payload.merge_distance,
                    denoise=payload.denoise,
                    tolerance=payload.tolerance,
                    transparent=payload.transparent_background,
                    gradients=payload.gradients,
                    smoothing=payload.smoothing,
                )
                return ReconstructResponse(
                    svg=colour_result.svg,
                    width=colour_result.width,
                    height=colour_result.height,
                    contour_count=sum(layer.rings for layer in colour_result.layers),
                    summary={
                        "total": colour_result.total_shapes,
                        "layers": len(colour_result.layers),
                    },
                    shapes=[],
                    mode="color",
                    layers=[
                        {
                            "color": layer.color,
                            "pixels": layer.pixels,
                            "rings": layer.rings,
                            "shapes": layer.shapes,
                            "path_data": layer.path_data,
                            "fill": layer.fill,
                            "defs": layer.defs,
                        }
                        for layer in colour_result.layers
                    ],
                )

            result = reconstruct_base64(
                payload.image,
                ReconstructionOptions(
                    threshold=payload.threshold,
                    invert=payload.invert,
                    max_side=payload.max_side,
                    min_area=payload.min_area,
                    simplify_tolerance=payload.simplify_tolerance,
                    tolerance=payload.tolerance,
                    polygon_max_vertices=payload.polygon_max_vertices,
                    fit_curves=payload.fit_curves,
                    bezier_error=payload.bezier_error,
                    fill=payload.fill,
                    fill_color=payload.fill_color,
                    smoothing=payload.smoothing,
                ),
            )
        except ReconstructionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return ReconstructResponse(
            svg=result.svg,
            width=result.width,
            height=result.height,
            contour_count=result.contour_count,
            summary=result.summary,
            shapes=result.shapes,
            mode="mono",
        )

    # -- projects ------------------------------------------------------

    def _load_project_or_http(store: ProjectStore, project_id: str) -> ProjectDocument:
        """Load a project, mapping the three storage errors to HTTP once."""
        try:
            return store.load(project_id)
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail="project not found") from exc
        except ProjectError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/v1/projects", response_model=ProjectsResponse)
    def list_projects() -> ProjectsResponse:
        return ProjectsResponse(
            projects=[
                {
                    "project_id": p.project_id,
                    "name": p.name,
                    "updated_at": p.updated_at,
                    "object_count": p.object_count,
                }
                for p in project_store.list()
            ]
        )

    @app.post("/api/v1/projects", status_code=201, response_model=ProjectCreatedResponse)
    def create_project(payload: ProjectCreateRequest | None = None) -> ProjectCreatedResponse:
        document = project_store.create(name=(payload.name if payload else ""))
        return ProjectCreatedResponse(project_id=document.project_id, name=document.name)

    @app.get("/api/v1/projects/{project_id}", response_model=ProjectDocumentOut)
    def get_project(project_id: str) -> dict[str, Any]:
        return _load_project_or_http(project_store, project_id).to_dict()

    @app.put("/api/v1/projects/{project_id}", response_model=SaveProjectResponse)
    def save_project(project_id: str, document: ProjectDocumentOut) -> SaveProjectResponse:
        try:
            parsed = ProjectDocument.from_dict(document.model_dump())
        except DocumentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if parsed.project_id != project_id:
            raise HTTPException(
                status_code=422,
                detail="project_id in the body does not match the URL",
            )
        try:
            path = project_store.save(parsed)
        except (InvalidProjectIdError, ProjectError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return SaveProjectResponse(saved=True, path=str(path))

    @app.delete("/api/v1/projects/{project_id}", status_code=204)
    def delete_project(project_id: str) -> None:
        try:
            project_store.delete(project_id)
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail="project not found") from exc

    @app.get(
        "/api/v1/projects/{project_id}/export/svg",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}}}},
    )
    def export_project_svg(project_id: str, profile: str = "standard") -> Response:
        document = _load_project_or_http(project_store, project_id)
        if profile not in PROFILES:
            raise HTTPException(
                status_code=422,
                detail=f"unknown profile {profile!r}; use one of {list(PROFILES)}",
            )
        try:
            content = export_svg(document, profile=profile)  # type: ignore[arg-type]
        except ExportError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(content=content, media_type="image/svg+xml")

    @app.get("/api/v1/export/formats", response_model=ExportFormatsResponse)
    def export_formats() -> ExportFormatsResponse:
        return ExportFormatsResponse(
            formats=[
                {
                    "format": name,
                    "media_type": media_type,
                    "extension": extension,
                }
                for name, (media_type, extension) in EXPORT_FORMATS.items()
            ],
            profiles=list(PROFILES),
        )

    @app.get("/api/v1/projects/{project_id}/export/{fmt}")
    def export_project(
        project_id: str,
        fmt: str,
        width: int | None = None,
        height: int | None = None,
        profile: str = "standard",
    ) -> Response:
        """Export as svg, pdf or eps.

        ``profile`` applies to SVG (standard / flattened / blender). PDF and
        EPS always use folded geometry, so they open correctly everywhere.
        """
        if fmt not in EXPORT_FORMATS:
            raise HTTPException(
                status_code=422,
                detail=f"unknown format {fmt!r}; use one of {list(EXPORT_FORMATS)}",
            )
        if profile not in PROFILES:
            raise HTTPException(
                status_code=422,
                detail=f"unknown profile {profile!r}; use one of {list(PROFILES)}",
            )
        document = _load_project_or_http(project_store, project_id)
        media_type, _ = EXPORT_FORMATS[fmt]
        try:
            if fmt == "svg":
                content: bytes | str = export_svg(
                    document, profile=profile, width=width, height=height  # type: ignore[arg-type]
                )
            elif fmt == "pdf":
                content = export_pdf(document, width=width, height=height)
            else:
                content = export_eps(document, width=width, height=height)
        except (ExportError, PdfError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{project_id}.{EXPORT_FORMATS[fmt][1]}"'
            },
        )

    @app.post(
        "/api/v1/projects/{project_id}/manual",
        response_class=Response,
        responses={200: {"content": {"text/html": {}}}},
    )
    def generate_project_manual(
        project_id: str,
        payload: ManualRequest | None = None,
    ) -> Response:
        document = _load_project_or_http(project_store, project_id)
        body = payload or ManualRequest()
        try:
            manual = build_manual_html(
                BrandManualInput(
                    brand_name=body.brand_name or document.name or document.project_id,
                    logo_svg=export_svg(document),
                    tagline=body.tagline,
                )
            )
        except ManualError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(content=manual, media_type="text/html")

    return app


app = create_app()
