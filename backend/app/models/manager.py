"""Model installation: resumable download, checksum verification, local index.

Models are installed only on explicit user request, never bundled with the
application. A download can be paused and resumed (HTTP Range), is verified
against the manifest SHA-256 before being activated, and can be removed at
any time (docs/archive/06, docs/11).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from app.models.catalog import ModelCatalog
from app.net import NetworkError, OfflineModeError, open_download

INDEX_NAME = "index.json"
MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _safe_model_id(model_id: str) -> str:
    """Model ids become directory names and index keys; never trust raw input."""
    if not MODEL_ID_PATTERN.match(model_id) or ".." in model_id:
        raise ModelError(f"invalid model id: {model_id!r}")
    return model_id


CHUNK_SIZE = 1024 * 1024


class ModelError(Exception):
    """Base error for model management."""


class ModelNotFoundError(ModelError):
    """The requested model is not in the catalog."""


class ChecksumError(ModelError):
    """Downloaded content does not match the manifest hash."""


class ModelOfflineError(ModelError):
    """Offline mode forbids the download."""


class Fetcher(Protocol):
    """Downloads `url` into `destination`, appending from `offset`."""

    def fetch(
        self,
        url: str,
        destination: Path,
        offset: int = 0,
        on_chunk: Callable[[int], None] | None = None,
    ) -> int: ...


class UrlFetcher:
    """Default fetcher using HTTP with Range-based resume."""

    def fetch(
        self,
        url: str,
        destination: Path,
        offset: int = 0,
        on_chunk: Callable[[int], None] | None = None,
    ) -> int:
        request = urllib.request.Request(url, headers={"User-Agent": "VectorForge"})
        if offset:
            request.add_header("Range", f"bytes={offset}-")
        written = 0
        try:
            with (
                # Public HTTPS hosts only, also after redirects (app/net.py).
                open_download(request, timeout=60) as response,
                open(destination, "ab") as out,
            ):
                if offset:
                    # A server that ignores Range answers 200 with the whole file;
                    # appending it after the partial bytes would corrupt the
                    # download, so refuse instead.
                    status = getattr(response, "status", 200)
                    content_range = response.headers.get("Content-Range", "")
                    if status != 206 or not content_range.startswith(f"bytes {offset}-"):
                        raise ModelError(
                            f"server did not honour the resume range for {url!r} "
                            f"(status {status}, range {content_range!r})"
                        )
                while chunk := response.read(CHUNK_SIZE):
                    out.write(chunk)
                    written += len(chunk)
                    if on_chunk:
                        on_chunk(written)
        except urllib.error.HTTPError as exc:
            raise ModelError(
                f"download failed for {url!r}: HTTP {exc.code} {exc.reason}"
            ) from exc
        except OfflineModeError as exc:
            raise ModelOfflineError(str(exc)) from exc
        except NetworkError as exc:
            raise ModelError(f"download refused: {exc}") from exc
        except (OSError, urllib.error.URLError) as exc:
            raise ModelError(f"download failed for {url!r}: {exc}") from exc
        return written


@dataclass(frozen=True)
class InstalledModel:
    id: str
    path: Path
    sha256: str
    size_bytes: int
    installed_at: str


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ModelManager:
    """Installs, verifies and removes models inside `models_dir`."""

    def __init__(
        self,
        models_dir: str | Path,
        catalog: ModelCatalog,
        fetcher: Fetcher | None = None,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.catalog = catalog
        self.fetcher: Fetcher = fetcher or UrlFetcher()
        self._index_path = self.models_dir / INDEX_NAME

    # -- index ---------------------------------------------------------

    def _load_index(self) -> dict[str, dict]:
        if not self._index_path.exists():
            return {}
        try:
            data = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelError(f"model index is corrupted: {self._index_path}") from exc
        if not isinstance(data, Mapping):
            raise ModelError(f"model index is malformed: {self._index_path}")
        models = data.get("models")
        if not isinstance(models, dict):
            raise ModelError(f"model index is malformed: {self._index_path}")
        for model_id, record in models.items():
            if not isinstance(record, Mapping):
                raise ModelError(f"model index entry {model_id!r} is malformed")
            for field in ("path", "sha256", "installed_at"):
                if not isinstance(record.get(field), str) or not record[field]:
                    raise ModelError(f"model index entry {model_id!r} has no {field}")
            size = record.get("size_bytes")
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                raise ModelError(f"model index entry {model_id!r} has no size_bytes")
        return models

    def _save_index(self, models: dict[str, dict]) -> None:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"models": models}, ensure_ascii=False, indent=2, sort_keys=True)
        temporary = self._index_path.with_name(self._index_path.name + ".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(self._index_path)

    # -- queries -------------------------------------------------------

    def list_installed(self) -> list[InstalledModel]:
        result = []
        for model_id, record in sorted(self._load_index().items()):
            result.append(
                InstalledModel(
                    id=model_id,
                    path=Path(record["path"]),
                    sha256=str(record["sha256"]),
                    size_bytes=int(record["size_bytes"]),
                    installed_at=str(record["installed_at"]),
                )
            )
        return result

    def is_installed(self, model_id: str) -> bool:
        return model_id in self._load_index()

    def verify(self, model_id: str) -> bool:
        """True when the installed file matches the manifest size and hash."""
        manifest = self.catalog.by_id(model_id)
        if manifest is None:
            raise ModelNotFoundError(model_id)
        record = self._load_index().get(model_id)
        if record is None:
            return False
        files = record.get("files")
        if files:
            for item in files:
                path = Path(item["path"])
                if not path.exists() or path.stat().st_size != item["size_bytes"]:
                    return False
                if _sha256_file(path) != str(item["sha256"]).lower():
                    return False
            return True
        path = Path(record["path"])
        if not path.exists() or path.stat().st_size != manifest.size_bytes:
            return False
        return _sha256_file(path) == manifest.sha256.lower()

    # -- mutations -----------------------------------------------------

    def install(
        self,
        model_id: str,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> InstalledModel:
        """Download (or resume), verify and activate a model."""
        _safe_model_id(model_id)
        manifest = self.catalog.by_id(model_id)
        if manifest is None:
            raise ModelNotFoundError(model_id)

        if self.is_installed(model_id) and self.verify(model_id):
            return next(m for m in self.list_installed() if m.id == model_id)

        files = manifest.download_files
        total_bytes = sum(item.size_bytes for item in files)
        target_dir = self.models_dir / model_id
        target_dir.mkdir(parents=True, exist_ok=True)
        written_before = 0
        records: list[dict[str, Any]] = []

        for item in files:
            target = target_dir / item.path
            target.parent.mkdir(parents=True, exist_ok=True)
            partial_path = target.with_name(target.name + ".part")

            offset = partial_path.stat().st_size if partial_path.exists() else 0
            if offset > item.size_bytes:
                partial_path.unlink()
                offset = 0

            def chunk_progress(
                written: int,
                _offset: int = offset,
                _before: int = written_before,
                _limit: int = item.size_bytes,
            ) -> None:
                if _offset + written > _limit:
                    # A server that keeps sending must not fill the disk.
                    raise ModelError(f"server sent more than the {_limit} bytes in the catalog")
                if on_progress:
                    on_progress(_before + _offset + written, total_bytes)

            self.fetcher.fetch(item.url, partial_path, offset, chunk_progress)

            downloaded = partial_path.stat().st_size if partial_path.exists() else 0
            if downloaded != item.size_bytes:
                raise ModelError(
                    f"incomplete download for {model_id!r}: {item.path} "
                    f"{downloaded} of {item.size_bytes} bytes"
                )

            digest = _sha256_file(partial_path)
            if digest != item.sha256.lower():
                partial_path.unlink(missing_ok=True)
                raise ChecksumError(
                    f"checksum mismatch for {model_id!r} file {item.path!r}: "
                    f"expected {item.sha256}, got {digest}"
                )

            os.replace(partial_path, target)
            records.append(
                {
                    "path": str(target),
                    "sha256": digest,
                    "size_bytes": item.size_bytes,
                }
            )
            written_before += item.size_bytes

        primary = records[0]
        record = InstalledModel(
            id=model_id,
            path=Path(primary["path"]),
            sha256=primary["sha256"],
            size_bytes=sum(item["size_bytes"] for item in records),
            installed_at=_now(),
        )
        index = self._load_index()
        index[model_id] = {
            **primary,
            "files": records,
            "installed_at": record.installed_at,
        }
        self._save_index(index)
        return record

    def remove(self, model_id: str) -> None:
        """Delete an installed model and its index entry."""
        _safe_model_id(model_id)
        index = self._load_index()
        record = index.pop(model_id, None)
        if record is None:
            raise ModelNotFoundError(model_id)
        files = record.get("files") or [record]
        root = self.models_dir.resolve()
        for item in files:
            path = Path(item["path"]).resolve()
            if not path.is_relative_to(root):
                # The index is a plain file; never delete what it points to
                # outside the models folder.
                raise ModelError(f"model index points outside the models folder: {path}")
            if path.exists():
                path.unlink()
            parent = path.parent
            while parent != root and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
        self._save_index(index)
