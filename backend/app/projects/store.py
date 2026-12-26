"""Project storage on disk.

Projects are `.vfd` archives in a workspace directory (default: the user
data directory). Project ids double as file names, so they are strictly
validated to prevent path traversal (docs/08, docs/14).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.formats.document import DocumentError, ProjectDocument
from app.formats.vfd import VfdError, read_vfd, write_vfd

logger = logging.getLogger(__name__)

PROJECT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PROJECT_EXTENSION = ".vfd"


class ProjectError(Exception):
    """Base project storage error."""


class ProjectValidationError(ProjectError):
    """The caller supplied an invalid document."""


class ProjectStorageError(ProjectError):
    """A stored project cannot be read or is malformed."""


class ProjectNotFoundError(ProjectError):
    """No project with that id exists."""


class InvalidProjectIdError(ProjectValidationError):
    """The id is not a safe file name."""


@dataclass(frozen=True)
class ProjectInfo:
    project_id: str
    name: str
    path: Path
    updated_at: str
    object_count: int


def validate_project_id(project_id: str) -> str:
    if not PROJECT_ID_PATTERN.match(project_id):
        raise InvalidProjectIdError(f"invalid project id: {project_id!r}")
    return project_id


class ProjectStore:
    """Creates, loads, saves, lists and deletes VFD projects."""

    def __init__(self, workspace_dir: str | Path) -> None:
        self.workspace_dir = Path(workspace_dir)

    def _path(self, project_id: str) -> Path:
        return self.workspace_dir / f"{validate_project_id(project_id)}{PROJECT_EXTENSION}"

    def create(self, name: str = "", project_id: str | None = None) -> ProjectDocument:
        document = ProjectDocument(
            project_id=project_id or f"prj-{uuid.uuid4().hex[:12]}",
            name=name,
        )
        self.save(document)
        return document

    def save(
        self,
        document: ProjectDocument,
        assets: Mapping[str, bytes] | None = None,
    ) -> Path:
        problems = document.validate()
        if problems:
            raise ProjectValidationError("document is invalid: " + "; ".join(problems))
        path = self._path(document.project_id)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        created_at = None
        inherited_assets = assets
        if path.exists():
            try:
                archive = read_vfd(path)
                created_at = archive.manifest.created_at
                if assets is None:
                    # A document-only save (the PUT endpoint) must not drop
                    # the original image, masks or references.
                    inherited_assets = archive.assets
            except VfdError:
                # A corrupt previous archive is replaced, not carried forward.
                created_at = None
        write_vfd(
            path,
            document.to_dict(),
            assets=inherited_assets,
            project_id=document.project_id,
            created_at=created_at,
        )
        return path

    def load(self, project_id: str) -> ProjectDocument:
        path = self._path(project_id)
        if not path.exists():
            raise ProjectNotFoundError(project_id)
        try:
            archive = read_vfd(path)
        except VfdError as exc:
            raise ProjectStorageError(f"could not read project {project_id!r}: {exc}") from exc
        try:
            return ProjectDocument.from_dict(archive.project)
        except DocumentError as exc:
            raise ProjectStorageError(f"project {project_id!r} is malformed: {exc}") from exc

    def assets(self, project_id: str) -> dict[str, bytes]:
        """Extra files stored in the archive; empty for a new or damaged one."""
        path = self._path(project_id)
        try:
            return dict(read_vfd(path).assets) if path.exists() else {}
        except VfdError as exc:
            logger.warning("assets of project %s are unreadable: %s", project_id, exc)
            return {}

    def list(self) -> list[ProjectInfo]:
        if not self.workspace_dir.exists():
            return []
        infos: list[ProjectInfo] = []
        for path in sorted(self.workspace_dir.glob(f"*{PROJECT_EXTENSION}")):
            try:
                archive = read_vfd(path, verify_integrity=False)
                document = ProjectDocument.from_dict(archive.project)
            except (VfdError, DocumentError) as exc:
                logger.warning("skipping unreadable project %s: %s", path, exc)
                continue
            infos.append(
                ProjectInfo(
                    project_id=document.project_id,
                    name=document.name,
                    path=path,
                    updated_at=archive.manifest.updated_at,
                    object_count=len(document.objects),
                )
            )
        return infos

    def delete(self, project_id: str) -> None:
        path = self._path(project_id)
        if not path.exists():
            raise ProjectNotFoundError(project_id)
        path.unlink()
