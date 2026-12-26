"""Save and open the canvas exactly as the user left it.

The ``.vfd`` archive keeps three things: ``project.json`` with editable
objects for every other consumer, ``scene.json`` with the layers of the
desktop window, and the original picture.
"""

from __future__ import annotations

import base64
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field, ValidationError

from app.api.errors import ApiError
from app.engines.reconstruct import ReconstructionError, decode_base64_image
from app.export.svg_export import export_svg
from app.formats.document import DocumentError, ProjectDocument
from app.formats.inherit import self_contained_document
from app.formats.svg import SvgError
from app.projects.store import (
    InvalidProjectIdError,
    ProjectError,
    ProjectNotFoundError,
    ProjectStore,
)

SCENE_ASSET = "scene.json"
SOURCE_ASSET = "source/image"
MAX_LAYERS = 2_000
MAX_TEXT = 20 * 1024 * 1024
MEDIA_BY_SIGNATURE = (
    (b"\x89PNG", "image/png"),
    (b"\xff\xd8", "image/jpeg"),
    (b"RIFF", "image/webp"),
)


class SceneLayer(BaseModel):
    id: str = Field(max_length=200)
    name: str = Field(max_length=500)
    method: str = Field(max_length=100)
    points: int = Field(ge=0)
    svg: str = Field(max_length=MAX_TEXT)
    visible: bool = True
    locked: bool = False
    dx: float = 0.0
    dy: float = 0.0
    color: str = Field(default="", max_length=200)


class Scene(BaseModel):
    width: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)
    layers: list[SceneLayer] = Field(default_factory=list, max_length=MAX_LAYERS)
    notes: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_LAYERS)


class SaveSceneRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    svg: str = Field(description="all layers as one SVG document", max_length=MAX_TEXT)
    scene: Scene
    source_image: str | None = Field(
        default=None, description="data URL; null keeps the picture stored earlier"
    )


class SceneResponse(BaseModel):
    project_id: str
    name: str
    scene: Scene
    source_image: str | None = None


def _source_url(data: bytes | None) -> str | None:
    if not data:
        return None
    media = next((kind for magic, kind in MEDIA_BY_SIGNATURE if data.startswith(magic)), None)
    return f"data:{media};base64,{base64.b64encode(data).decode()}" if media else None


def _scene_from_document(document: ProjectDocument) -> Scene:
    """One layer for projects that were created through the plain API."""
    markup = export_svg(document)
    inner = markup[markup.index(">") + 1 : markup.rindex("</svg>")] if "</svg>" in markup else ""
    layers = (
        [SceneLayer(id="layer-1", name=document.name, method="svg", points=0, svg=inner)]
        if inner
        else []
    )
    return Scene(width=512, height=512, layers=layers)


def register_scene_routes(app: FastAPI, store: ProjectStore) -> None:
    @app.put("/api/v1/projects/{project_id}/scene", response_model=SceneResponse)
    def save_scene(project_id: str, request: SaveSceneRequest) -> SceneResponse:
        try:
            document = self_contained_document(request.svg, name=request.name)
            document.project_id = project_id
            assets = {
                name: data
                for name, data in store.assets(project_id).items()
                if name != SCENE_ASSET
            }
            assets[SCENE_ASSET] = request.scene.model_dump_json().encode("utf-8")
            if request.source_image is not None:
                assets[SOURCE_ASSET] = decode_base64_image(request.source_image)
            store.save(document, assets)
        except InvalidProjectIdError as exc:
            raise ApiError(422, "invalid", str(exc)) from exc
        except (SvgError, DocumentError) as exc:
            raise ApiError(422, "svg_invalid", str(exc)) from exc
        except ReconstructionError as exc:
            raise ApiError(422, "image_unreadable", str(exc)) from exc
        except (ProjectError, OSError) as exc:
            raise ApiError(500, "disk", str(exc)) from exc
        return SceneResponse(project_id=project_id, name=request.name, scene=request.scene)

    @app.get("/api/v1/projects/{project_id}/scene", response_model=SceneResponse)
    def open_scene(project_id: str) -> SceneResponse:
        try:
            document = store.load(project_id)
            assets = store.assets(project_id)
            scene = (
                Scene.model_validate_json(assets[SCENE_ASSET])
                if SCENE_ASSET in assets
                else _scene_from_document(document)
            )
        except InvalidProjectIdError as exc:
            raise ApiError(422, "invalid", str(exc)) from exc
        except ProjectNotFoundError as exc:
            raise ApiError(404, "not_found", "project not found") from exc
        except (ProjectError, ValidationError) as exc:
            raise ApiError(500, "project_damaged", str(exc)) from exc
        return SceneResponse(
            project_id=project_id,
            name=document.name,
            scene=scene,
            source_image=_source_url(assets.get(SOURCE_ASSET)),
        )
