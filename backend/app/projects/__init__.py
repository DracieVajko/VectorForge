"""Project storage: VFD archives in a workspace directory.

Project ids double as file names, so they are strictly validated to prevent
path traversal. Validation errors (422) and storage errors (500) are separate
types so the API can map them without guessing.
"""

from __future__ import annotations

from app.projects.store import (
    InvalidProjectIdError,
    ProjectError,
    ProjectInfo,
    ProjectNotFoundError,
    ProjectStorageError,
    ProjectStore,
    ProjectValidationError,
    validate_project_id,
)

__all__ = [
    "InvalidProjectIdError",
    "ProjectError",
    "ProjectInfo",
    "ProjectNotFoundError",
    "ProjectStorageError",
    "ProjectStore",
    "ProjectValidationError",
    "validate_project_id",
]
