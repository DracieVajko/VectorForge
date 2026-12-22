"""Export engines: SVG, PDF, EPS and interchange formats.

:func:`export_document` is the single boundary the API (and any other
consumer) uses. The writers keep their natural return type - SVG and EPS are
text, PDF is binary - and this module is the only place that normalizes them
to encoded bytes plus a media type.
"""

from __future__ import annotations

from typing import cast

from app.export.errors import ExportError
from app.formats.document import ProjectDocument

# Insertion order is the order the API lists formats in.
MEDIA_TYPES: dict[str, str] = {
    "svg": "image/svg+xml",
    "pdf": "application/pdf",
    "eps": "application/postscript",
}
EXTENSIONS: dict[str, str] = {"svg": "svg", "pdf": "pdf", "eps": "eps"}


def export_document(
    document: ProjectDocument,
    fmt: str,
    *,
    profile: str = "standard",
    width: float | None = None,
    height: float | None = None,
) -> tuple[bytes, str]:
    """Export ``document`` as ``fmt``: returns ``(content, media_type)``.

    Raises:
        ExportError: for an unknown format or profile, or geometry the
            requested format cannot represent.
    """
    # Imported here: the writers import app.export.errors, which would make a
    # module-level import of them circular through this package's __init__.
    from app.export.eps import export_eps
    from app.export.pdf import export_pdf
    from app.export.svg_export import PROFILES, Profile, export_svg

    if fmt not in MEDIA_TYPES:
        raise ExportError(f"unknown format {fmt!r}; use one of {list(MEDIA_TYPES)}")
    if profile not in PROFILES:
        raise ExportError(f"unknown profile {profile!r}; use one of {list(PROFILES)}")
    if fmt == "svg":
        markup = export_svg(document, profile=cast(Profile, profile), width=width, height=height)
        return markup.encode("utf-8"), MEDIA_TYPES[fmt]
    if fmt == "pdf":
        return export_pdf(document, width=width, height=height), MEDIA_TYPES[fmt]
    return export_eps(document, width=width, height=height).encode("utf-8"), MEDIA_TYPES[fmt]
