"""Project store tests: lifecycle, validation and path traversal safety."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.formats.document import ProjectDocument, VectorObject
from app.projects.store import (
    InvalidProjectIdError,
    ProjectNotFoundError,
    ProjectStorageError,
    ProjectStore,
    ProjectValidationError,
    validate_project_id,
)


class TestProjectStore:
    def test_create_save_load_roundtrip(self, tmp_path: Path) -> None:
        store = ProjectStore(tmp_path / "projects")
        document = store.create(name="My logo", project_id="prj-test")
        document.add_object(
            VectorObject(object_id="obj-1", type="primitive",
                         geometry={"type": "circle", "cx": 1, "cy": 2, "r": 3})
        )
        store.save(document, assets={"assets/source.png": b"PNG"})

        loaded = store.load("prj-test")
        assert loaded.name == "My logo"
        assert loaded.objects["obj-1"].geometry["r"] == 3

    def test_manifest_identity_matches_the_document(self, tmp_path: Path) -> None:
        from app.formats.vfd import read_vfd

        store = ProjectStore(tmp_path / "projects")
        document = store.create(name="A", project_id="prj-fixed-id")
        path = store.workspace_dir / "prj-fixed-id.vfd"
        created = read_vfd(path).manifest.created_at
        store.save(document)
        manifest = read_vfd(path).manifest
        assert manifest.project_id == "prj-fixed-id"
        assert manifest.created_at == created

    def test_saving_without_assets_keeps_existing_assets(self, tmp_path: Path) -> None:
        from app.formats.vfd import read_vfd

        store = ProjectStore(tmp_path / "projects")
        document = store.create(name="Assets", project_id="prj-assets")
        store.save(document, assets={"assets/source.png": b"PNG"})

        loaded = store.load("prj-assets")
        store.save(loaded)  # the PUT endpoint saves the document only

        archive = read_vfd(store.workspace_dir / "prj-assets.vfd")
        assert archive.assets["assets/source.png"] == b"PNG"

    def test_list_returns_saved_projects(self, tmp_path: Path) -> None:
        store = ProjectStore(tmp_path / "projects")
        store.create(name="A", project_id="prj-a")
        store.create(name="B", project_id="prj-b")

        projects = {p.project_id: p for p in store.list()}
        assert set(projects) == {"prj-a", "prj-b"}
        assert projects["prj-a"].name == "A"

    def test_load_missing_project_raises(self, tmp_path: Path) -> None:
        store = ProjectStore(tmp_path / "projects")
        with pytest.raises(ProjectNotFoundError):
            store.load("prj-missing")

    def test_delete_removes_file(self, tmp_path: Path) -> None:
        store = ProjectStore(tmp_path / "projects")
        store.create(project_id="prj-gone")
        store.delete("prj-gone")
        with pytest.raises(ProjectNotFoundError):
            store.load("prj-gone")

    def test_invalid_document_is_rejected_on_save(self, tmp_path: Path) -> None:
        store = ProjectStore(tmp_path / "projects")
        document = ProjectDocument(project_id="prj-bad")
        document.add_object(VectorObject(object_id="x", type="primitive", parent_id="ghost"))
        with pytest.raises(ProjectValidationError, match="invalid"):
            store.save(document)

    def test_corrupt_archive_raises_a_storage_error(self, tmp_path: Path) -> None:
        workspace = tmp_path / "projects"
        workspace.mkdir(parents=True)
        (workspace / "broken.vfd").write_bytes(b"not a zip")
        store = ProjectStore(workspace)
        with pytest.raises(ProjectStorageError):
            store.load("broken")

    @pytest.mark.parametrize("bad_id", ["../evil", "a/b", "a\\b", "", ".hidden", "a" * 65])
    def test_path_traversal_ids_are_rejected(self, tmp_path: Path, bad_id: str) -> None:
        store = ProjectStore(tmp_path / "projects")
        with pytest.raises(InvalidProjectIdError):
            store.load(bad_id)
        assert not (tmp_path / "evil.vfd").exists()

    def test_valid_id_pattern(self) -> None:
        assert validate_project_id("prj-123_ABC") == "prj-123_ABC"

    def test_corrupt_project_is_not_listed(self, tmp_path: Path) -> None:
        workspace = tmp_path / "projects"
        workspace.mkdir(parents=True)
        (workspace / "broken.vfd").write_bytes(b"not a zip")
        store = ProjectStore(workspace)
        assert store.list() == []
