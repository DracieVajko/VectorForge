"""Shared export errors.

Every writer (SVG, PDF, EPS) raises a subclass of :class:`ExportError`, so the
API layer maps any export failure to one HTTP status without importing the
concrete writer's error type.
"""

from __future__ import annotations


class ExportError(Exception):
    """The document cannot be exported in the requested format."""


class PdfError(ExportError):
    """The document cannot be written as PDF."""


class EpsError(ExportError):
    """The document cannot be written as EPS."""
