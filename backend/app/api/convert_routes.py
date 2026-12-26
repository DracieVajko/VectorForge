"""Turn the artwork on the canvas into a file: SVG, PDF, EPS or brand manual."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel, Field

from app.api.errors import ApiError
from app.documentation.manual import (
    BrandManualInput,
    ColorSwatch,
    ManualError,
    TypographyEntry,
    build_manual_html,
)
from app.export import export_document
from app.export.errors import ExportError
from app.export.outline import outline_text
from app.export.pdf import parse_color
from app.formats.document import DocumentError, ProjectDocument
from app.formats.inherit import flatten_unsupported_gradients, self_contained_document
from app.formats.svg import SvgError, parse_svg

MAX_SVG_CHARACTERS = 20 * 1024 * 1024
MAX_SWATCHES = 12


class ExportRequest(BaseModel):
    svg: str = Field(min_length=1, max_length=MAX_SVG_CHARACTERS)
    format: Literal["svg", "pdf", "eps"]
    profile: Literal["standard", "flattened", "blender"] = "standard"
    width: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)


class ArtworkManualRequest(BaseModel):
    svg: str = Field(min_length=1, max_length=MAX_SVG_CHARACTERS)
    brand_name: str = Field(min_length=1, max_length=200)
    tagline: str = Field(default="", max_length=300)
    language: Literal["en", "sk"] = "en"


def _document(svg: str) -> ProjectDocument:
    try:
        return self_contained_document(svg)
    except (SvgError, DocumentError) as exc:
        raise ApiError(422, "svg_invalid", str(exc)) from exc


def _palette(document: ProjectDocument) -> tuple[ColorSwatch, ...]:
    """Solid colours really used in the artwork, most used first."""
    used: Counter[str] = Counter()
    for obj in document.objects.values():
        if obj.type == "group":
            continue
        for value in (obj.style.get("fill"), obj.style.get("stroke")):
            color = parse_color(value)
            if color is not None:
                used["#" + "".join(f"{round(part * 255):02x}" for part in color)] += 1
    return tuple(
        ColorSwatch(name=value.upper(), hex_value=value, role="")
        for value, _count in used.most_common(MAX_SWATCHES)
    )


def _typography(document: ProjectDocument) -> tuple[TypographyEntry, ...]:
    families = {
        str(obj.style["font-family"]): str(obj.style.get("font-weight", "Regular"))
        for obj in document.objects.values()
        if obj.type == "text" and obj.style.get("font-family")
    }
    return tuple(
        TypographyEntry(role=family, font_family=family, weight=weight)
        for family, weight in families.items()
    )


def register_convert_routes(app: FastAPI) -> None:
    @app.post("/api/v1/export", response_class=Response)
    def export_artwork(request: ExportRequest) -> Response:
        document = _document(request.svg)
        if request.format != "svg":
            outline_text(document)
            flatten_unsupported_gradients(document)
        try:
            content, media_type = export_document(
                document,
                request.format,
                profile=request.profile,
                width=request.width,
                height=request.height,
            )
        except ExportError as exc:
            raise ApiError(422, "export_failed", str(exc)) from exc
        return Response(content=content, media_type=media_type)

    @app.post("/api/v1/manual", response_class=Response)
    def artwork_manual(request: ArtworkManualRequest) -> Response:
        document = _document(request.svg)
        try:
            manual = build_manual_html(
                BrandManualInput(
                    brand_name=request.brand_name,
                    # Sanitized markup: the manual opens in a normal browser.
                    logo_svg=parse_svg(request.svg).to_svg(),
                    palette=_palette(document),
                    typography=_typography(document),
                    tagline=request.tagline,
                    language=request.language,
                )
            )
        except (ManualError, SvgError) as exc:
            raise ApiError(422, "export_failed", str(exc)) from exc
        return Response(content=manual, media_type="text/html; charset=utf-8")
