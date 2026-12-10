"""Dataset Studio: local training pairs for a raster-to-vector model.

Each dataset lives under the app data folder:

    datasets/<dataset-id>/dataset.json
    datasets/<dataset-id>/images/<sample-id>.png
    datasets/<dataset-id>/vectors/<sample-id>.svg
    datasets/<dataset-id>/dataset.jsonl        (export)
    datasets/<dataset-id>/training/...        (generated bundle)

Nothing is uploaded. Images are decoded and size-checked, SVG is sanitized,
and every write is atomic.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

from app.formats.image import ImageError, image_info
from app.formats.svg import SvgError, parse_svg

DATASET_ID = re.compile(r"^ds-[0-9a-f]{32}$")
SAMPLE_ID = re.compile(r"^sample-[0-9a-f]{32}$")
EXTENSIONS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_SVG_BYTES = 8 * 1024 * 1024
MAX_PROMPT = 2000


class DatasetError(Exception):
    """Base dataset error."""


class DatasetValidationError(DatasetError):
    """The name, prompt, image or SVG is invalid."""


class DatasetNotFoundError(DatasetError):
    """No dataset or sample with that id."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class DatasetStore:
    """Create datasets, add samples and export training artifacts."""

    def __init__(self, datasets_dir: str | Path) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self.load_warnings: list[str] = []

    def _path(self, dataset_id: str) -> Path:
        if not DATASET_ID.match(dataset_id):
            raise DatasetNotFoundError(f"invalid dataset id: {dataset_id!r}")
        path = self.root / dataset_id
        if not path.is_dir():
            raise DatasetNotFoundError(f"dataset not found: {dataset_id!r}")
        return path

    def directory(self, dataset_id: str) -> Path:
        """Public dataset directory (validated)."""
        return self._path(dataset_id)

    def _read(self, dataset_id: str) -> dict[str, Any]:
        path = self._path(dataset_id)
        try:
            data = json.loads((path / "dataset.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DatasetError(f"cannot read dataset {dataset_id!r}: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("samples"), list):
            raise DatasetError(f"dataset {dataset_id!r} has an invalid manifest")
        return data

    def _write(self, dataset_id: str, data: dict[str, Any]) -> None:
        data["updated_at"] = _now()
        path = self._path(dataset_id) / "dataset.json"
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(path)

    def create(self, name: str, description: str = "") -> dict[str, Any]:
        name = name.strip()
        if not name or len(name) > 120:
            raise DatasetValidationError("dataset name must be 1..120 characters")
        if len(description) > 2000:
            raise DatasetValidationError("description must be at most 2000 characters")
        dataset_id = f"ds-{uuid.uuid4().hex}"
        path = self.root / dataset_id
        (path / "images").mkdir(parents=True, exist_ok=False)
        (path / "vectors").mkdir()
        data = {
            "id": dataset_id,
            "name": name,
            "description": description.strip(),
            "created_at": _now(),
            "updated_at": _now(),
            "samples": [],
        }
        self._write(dataset_id, data)
        return data

    def get(self, dataset_id: str) -> dict[str, Any]:
        with self._lock:
            return self._read(dataset_id)

    def list(self) -> list[dict[str, Any]]:
        datasets: list[dict[str, Any]] = []
        with self._lock:
            for entry in sorted(self.root.iterdir()):
                if not entry.is_dir() or not DATASET_ID.match(entry.name):
                    continue
                try:
                    data = self._read(entry.name)
                except DatasetError as exc:
                    self.load_warnings.append(str(exc))
                    continue
                datasets.append(
                    {
                        "id": data["id"],
                        "name": data.get("name", ""),
                        "description": data.get("description", ""),
                        "samples": len(data.get("samples", [])),
                        "created_at": data.get("created_at", ""),
                        "updated_at": data.get("updated_at", ""),
                    }
                )
        return datasets

    def add_sample(
        self,
        dataset_id: str,
        image_bytes: bytes,
        svg_text: str,
        prompt: str,
    ) -> dict[str, Any]:
        if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
            raise DatasetValidationError("image must be non-empty and at most 32 MB")
        if len(svg_text.encode("utf-8")) > MAX_SVG_BYTES:
            raise DatasetValidationError("SVG must be at most 8 MB")
        prompt = prompt.strip()
        if not prompt or len(prompt) > MAX_PROMPT:
            raise DatasetValidationError("prompt must be 1..2000 characters")
        with self._lock:
            data = self._read(dataset_id)
            sample_id = f"sample-{uuid.uuid4().hex}"
            directory = self._path(dataset_id)
            temporary = directory / "images" / f".{sample_id}.tmp"
            try:
                temporary.write_bytes(image_bytes)
                info = image_info(temporary)
                extension = EXTENSIONS.get(info.format)
                if extension is None:
                    raise DatasetValidationError(f"unsupported image format: {info.format}")
                image_name = f"{sample_id}{extension}"
                temporary.replace(directory / "images" / image_name)
            except ImageError as exc:
                temporary.unlink(missing_ok=True)
                raise DatasetValidationError(str(exc)) from exc
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
            try:
                document = parse_svg(svg_text)
            except SvgError as exc:
                (directory / "images" / image_name).unlink(missing_ok=True)
                raise DatasetValidationError(str(exc)) from exc
            vector_name = f"{sample_id}.svg"
            vector_path = directory / "vectors" / vector_name
            vector_tmp = vector_path.with_suffix(".svg.tmp")
            vector_tmp.write_text(document.to_svg(), encoding="utf-8")
            vector_tmp.replace(vector_path)
            sample = {
                "id": sample_id,
                "image": f"images/{image_name}",
                "svg": f"vectors/{vector_name}",
                "prompt": prompt,
                "width": info.width,
                "height": info.height,
                "created_at": _now(),
            }
            data["samples"].append(sample)
            self._write(dataset_id, data)
            return sample

    def delete_sample(self, dataset_id: str, sample_id: str) -> None:
        if not SAMPLE_ID.match(sample_id):
            raise DatasetNotFoundError(f"invalid sample id: {sample_id!r}")
        with self._lock:
            data = self._read(dataset_id)
            sample = next(
                (item for item in data["samples"] if item.get("id") == sample_id), None
            )
            if sample is None:
                raise DatasetNotFoundError(f"sample not found: {sample_id!r}")
            data["samples"] = [
                item for item in data["samples"] if item.get("id") != sample_id
            ]
            self._write(dataset_id, data)
            directory = self._path(dataset_id)
            (directory / sample["image"]).unlink(missing_ok=True)
            (directory / sample["svg"]).unlink(missing_ok=True)

    def export_jsonl(self, dataset_id: str) -> tuple[Path, int]:
        with self._lock:
            data = self._read(dataset_id)
            directory = self._path(dataset_id)
            rows = []
            for sample in data["samples"]:
                if not (directory / sample["image"]).is_file():
                    continue
                if not (directory / sample["svg"]).is_file():
                    continue
                rows.append(
                    {
                        "id": sample["id"],
                        "image": sample["image"],
                        "svg": sample["svg"],
                        "prompt": sample["prompt"],
                        "width": sample["width"],
                        "height": sample["height"],
                    }
                )
            path = directory / "dataset.jsonl"
            temporary = path.with_suffix(".jsonl.tmp")
            temporary.write_text(
                "\n".join(json.dumps(row) for row in rows) + ("\n" if rows else ""),
                encoding="utf-8",
            )
            temporary.replace(path)
            return path, len(rows)

    def delete(self, dataset_id: str) -> None:
        with self._lock:
            path = self._path(dataset_id)
            shutil.rmtree(path, ignore_errors=True)
