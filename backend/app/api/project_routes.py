"""Project storage, export and brand-manual routes."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Response

from app.api.schemas import (
    ExportFormatOut,
    ExportFormatsResponse,
    ManualRequest,
    ProjectCreatedResponse,
    ProjectCreateRequest,
    ProjectDocumentOut,
    ProjectsResponse,
    ProjectSummaryOut,
    SaveProjectResponse,
)
from app.documentation.manual import BrandManualInput, ManualError, build_manual_html
from app.export import EXTENSIONS, MEDIA_TYPES, export_document
from app.export.errors import ExportError
from app.export.svg_export import PROFILES
from app.formats.document import DocumentError, ProjectDocument
from app.projects.store import (
    InvalidProjectIdError,
    ProjectError,
    ProjectNotFoundError,
    ProjectStorageError,
    ProjectStore,
    ProjectValidationError,
)

# Export format -> (media type, file extension), from the export boundary.
EXPORT_FORMATS: dict[str, tuple[str, str]] = {
    name: (MEDIA_TYPES[name], EXTENSIONS[name]) for name in MEDIA_TYPES
}


def _load_project_or_http(store: ProjectStore, project_id: str) -> ProjectDocument:
    """Load a project, mapping the three storage errors to HTTP once."""
    try:
        return store.load(project_id)
    except InvalidProjectIdError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail="project not found") from exc
    except ProjectStorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ProjectError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def register_project_routes(app: FastAPI, project_store: ProjectStore) -> None:
    @app.get("/api/v1/projects", response_model=ProjectsResponse)
    def list_projects() -> ProjectsResponse:
        return ProjectsResponse(
            projects=[
                ProjectSummaryOut(
                    project_id=p.project_id,
                    name=p.name,
                    updated_at=p.updated_at,
                    object_count=p.object_count,
                )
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
        except (InvalidProjectIdError, ProjectValidationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return SaveProjectResponse(saved=True, path=str(path))

    @app.delete("/api/v1/projects/{project_id}", status_code=204)
    def delete_project(project_id: str) -> None:
        try:
            project_store.delete(project_id)
        except InvalidProjectIdError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise HTTPException(status_code=404, detail="project not found") from exc

    def _export_response(
        project_id: str,
        fmt: str,
        *,
        profile: str = "standard",
        width: float | None = None,
        height: float | None = None,
    ) -> Response:
        """One export code path: same helper, headers and size types everywhere."""
        document = _load_project_or_http(project_store, project_id)
        try:
            content, media_type = export_document(
                document, fmt, profile=profile, width=width, height=height
            )
        except ExportError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{project_id}.{EXTENSIONS[fmt]}"'
            },
        )

    @app.get(
        "/api/v1/projects/{project_id}/export/svg",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}}}},
    )
    def export_project_svg(
        project_id: str,
        profile: str = "standard",
        width: float | None = None,
        height: float | None = None,
    ) -> Response:
        return _export_response(
            project_id, "svg", profile=profile, width=width, height=height
        )

    @app.get("/api/v1/export/formats", response_model=ExportFormatsResponse)
    def export_formats() -> ExportFormatsResponse:
        return ExportFormatsResponse(
            formats=[
                ExportFormatOut(
                    format=name,
                    media_type=media_type,
                    extension=extension,
                )
                for name, (media_type, extension) in EXPORT_FORMATS.items()
            ],
            profiles=list(PROFILES),
        )

    @app.get("/api/v1/projects/{project_id}/export/{fmt}")
    def export_project(
        project_id: str,
        fmt: str,
        width: float | None = None,
        height: float | None = None,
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
        return _export_response(
            project_id, fmt, profile=profile, width=width, height=height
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
                    logo_svg=export_document(document, "svg")[0].decode("utf-8"),
                    tagline=body.tagline,
                )
            )
        except ManualError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(content=manual, media_type="text/html")
