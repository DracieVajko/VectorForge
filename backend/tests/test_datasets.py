"""Dataset Studio storage, export, training bundle and API tests."""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import SidecarConfig
from app.datasets.store import DatasetNotFoundError, DatasetStore, DatasetValidationError
from app.datasets.training import write_training_bundle
from app.main import create_app

TOKEN = "dataset-session-token-1234567890"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="8" y="8" width="48" height="48" fill="#c81e28"/></svg>'


def png_bytes(size: int = 64) -> bytes:
    image = Image.new("RGB", (size, size), (255, 255, 255))
    ImageDraw.Draw(image).rectangle([8, 8, size - 8, size - 8], fill=(200, 30, 40))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_store(tmp_path: Path) -> DatasetStore:
    return DatasetStore(tmp_path / "datasets")


class TestDatasetStore:
    def test_create_add_list_export_and_delete(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        dataset = store.create("Logos", "AI logo corpus")
        assert dataset["name"] == "Logos"

        sample = store.add_sample(
            dataset["id"], png_bytes(), SVG, "Convert this logo to editable SVG."
        )
        assert sample["width"] == 64
        assert (store.directory(dataset["id"]) / sample["image"]).is_file()
        assert (store.directory(dataset["id"]) / sample["svg"]).is_file()

        listing = store.list()
        assert listing[0]["samples"] == 1
        loaded = store.get(dataset["id"])
        assert loaded["samples"][0]["prompt"].startswith("Convert")

        path, count = store.export_jsonl(dataset["id"])
        assert count == 1
        row = json.loads(path.read_text(encoding="utf-8").strip())
        assert row["image"].startswith("images/")
        assert row["svg"].startswith("vectors/")
        assert row["width"] == 64

        store.delete_sample(dataset["id"], sample["id"])
        assert store.get(dataset["id"])["samples"] == []
        store.delete(dataset["id"])
        with pytest.raises(DatasetNotFoundError):
            store.get(dataset["id"])

    def test_rejects_bad_inputs_and_path_traversal(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        with pytest.raises(DatasetValidationError):
            store.create("")
        dataset = store.create("Valid")
        with pytest.raises(DatasetValidationError):
            store.add_sample(dataset["id"], b"not an image", SVG, "prompt")
        try:
            unsafe = store.add_sample(
                dataset["id"], png_bytes(), "<svg><script>alert(1)</script></svg>", "prompt"
            )
        except DatasetValidationError:
            pass
        else:
            stored = (store.directory(dataset["id"]) / unsafe["svg"]).read_text(
                encoding="utf-8"
            )
            assert "<script" not in stored
        with pytest.raises(DatasetValidationError):
            store.add_sample(dataset["id"], png_bytes(), SVG, " ")
        with pytest.raises(DatasetNotFoundError):
            store.get("../escape")
        with pytest.raises(DatasetNotFoundError):
            store.delete_sample(dataset["id"], "../escape")

    def test_training_bundle_is_offline_and_dry_runs(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        dataset = store.create("Training")
        store.add_sample(dataset["id"], png_bytes(), SVG, "Draw this logo.")
        store.export_jsonl(dataset["id"])

        bundle = write_training_bundle(
            store.directory(dataset["id"]), base_model="unsloth/Qwen2.5-VL-7B-Instruct"
        )

        for key in ("config_path", "script_path", "requirements_path"):
            assert Path(bundle[key]).is_file()
        config = json.loads(Path(bundle["config_path"]).read_text(encoding="utf-8"))
        assert config["base_model"].startswith("unsloth/")
        assert config["dataset"].endswith("dataset.jsonl")
        script = Path(bundle["script_path"]).read_text(encoding="utf-8")
        assert "--dry-run" in script
        assert "unsloth" in script

        result = subprocess.run(
            [sys.executable, bundle["script_path"], "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert "dataset:" in result.stdout


def make_client(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            SidecarConfig(
                session_token=TOKEN,
                datasets_dir=str(tmp_path / "datasets"),
                jobs_dir=str(tmp_path / "jobs"),
                projects_dir=str(tmp_path / "projects"),
                models_dir=str(tmp_path / "models"),
            )
        ),
        base_url="http://127.0.0.1",
    )


class TestDatasetApi:
    def test_full_dataset_round_trip(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            created = client.post(
                "/api/v1/datasets", json={"name": "API logos"}, headers=AUTH
            )
            assert created.status_code == 201
            dataset = created.json()

            added = client.post(
                f"/api/v1/datasets/{dataset['id']}/samples",
                json={
                    "image": "data:image/png;base64,"
                    + base64.b64encode(png_bytes()).decode("ascii"),
                    "svg": SVG,
                    "prompt": "Trace this logo as editable SVG.",
                },
                headers=AUTH,
            )
            assert added.status_code == 201, added.text
            sample = added.json()
            assert sample["width"] == 64

            listing = client.get("/api/v1/datasets", headers=AUTH)
            assert listing.status_code == 200
            assert listing.json()["datasets"][0]["samples"] == 1

            exported = client.post(
                f"/api/v1/datasets/{dataset['id']}/export", headers=AUTH
            )
            assert exported.status_code == 200
            assert exported.json()["samples"] == 1
            assert exported.json()["rows"][0]["prompt"].startswith("Trace")

            training = client.post(
                f"/api/v1/datasets/{dataset['id']}/training",
                json={"epochs": 1},
                headers=AUTH,
            )
            assert training.status_code == 200, training.text
            assert training.json()["script_path"].endswith("train_unsloth.py")

            assert (
                client.delete(
                    f"/api/v1/datasets/{dataset['id']}/samples/{sample['id']}",
                    headers=AUTH,
                ).status_code
                == 204
            )
            assert (
                client.delete(f"/api/v1/datasets/{dataset['id']}", headers=AUTH).status_code
                == 204
            )
            assert client.get(f"/api/v1/datasets/{dataset['id']}", headers=AUTH).status_code == 404

    def test_training_requires_samples_and_auth(self, tmp_path) -> None:
        with make_client(tmp_path) as client:
            dataset = client.post(
                "/api/v1/datasets", json={"name": "Empty"}, headers=AUTH
            ).json()
            response = client.post(
                f"/api/v1/datasets/{dataset['id']}/training", json={}, headers=AUTH
            )
            assert response.status_code == 422
            assert client.get("/api/v1/datasets").status_code == 401
            assert client.get("/api/v1/datasets/ds-missing", headers=AUTH).status_code == 404
