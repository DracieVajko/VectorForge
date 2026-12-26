"""Model Center tests: catalog validation, hardware compatibility, install lifecycle."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.models.catalog import (
    CatalogError,
    ModelCatalog,
    ModelManifest,
    load_catalog,
    manifest_from_dict,
)
from app.models.hardware import GpuInfo, HardwareProfile, compatible_models, detect_hardware
from app.models.manager import (
    ChecksumError,
    ModelError,
    ModelManager,
    ModelNotFoundError,
)

PAYLOAD = b"MODEL-WEIGHTS-" * 64


def manifest(model_id: str = "vision.qwen3-vl-8b", **overrides) -> ModelManifest:
    data = {
        "id": model_id,
        "name": "Qwen3-VL 8B",
        "category": "vision",
        "capabilities": ["vision.understanding", "vision.relationships"],
        "license": "Apache-2.0",
        "source_url": "https://models.example/qwen3-vl-8b.bin",
        "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
        "size_bytes": len(PAYLOAD),
        "runtimes": ["ollama", "llama.cpp"],
        "min_ram_gb": 16.0,
        "min_vram_gb": 8.0,
    }
    data.update(overrides)
    return manifest_from_dict(data)


class FakeFetcher:
    """Deterministic fetcher: appends PAYLOAD[offset:] and reports chunks."""

    def __init__(self, payload: bytes = PAYLOAD, truncate: bool = False) -> None:
        self.payload = payload
        self.truncate = truncate
        self.offsets: list[int] = []

    def fetch(self, url, destination: Path, offset: int = 0, on_chunk=None) -> int:
        self.offsets.append(offset)
        data = self.payload[offset:]
        if self.truncate:
            data = data[: max(0, len(data) - 1)]
        written = 0
        for start in range(0, len(data), 32):
            chunk = data[start : start + 32]
            with open(destination, "ab") as handle:
                handle.write(chunk)
            written += len(chunk)
            if on_chunk:
                on_chunk(written)
        return written


class MultiFetcher:
    """Deterministic fetcher with one payload per model file URL."""

    def __init__(self, payloads: dict[str, bytes]) -> None:
        self.payloads = payloads

    def fetch(self, url, destination: Path, offset: int = 0, on_chunk=None) -> int:
        data = self.payloads[url][offset:]
        with open(destination, "ab") as handle:
            handle.write(data)
        if on_chunk:
            on_chunk(len(data))
        return len(data)


class TestUrlFetcher:
    class _Response:
        def __init__(self, status: int, body: bytes, content_range: str = "") -> None:
            self.status = status
            self._body = body
            self.headers = {"Content-Range": content_range} if content_range else {}

        def read(self, _size: int = -1) -> bytes:
            body, self._body = self._body, b""
            return body

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> bool:
            return False

    def test_resume_appends_when_the_server_honours_the_range(self, tmp_path, monkeypatch) -> None:
        from app.models import manager as module
        from app.models.manager import UrlFetcher

        destination = tmp_path / "model.bin.part"
        destination.write_bytes(b"0123")
        response = self._Response(206, b"4567", "bytes 4-7/8")
        monkeypatch.setattr(module, "open_download", lambda request, timeout: response)

        written = UrlFetcher().fetch("https://models.example/m.bin", destination, offset=4)

        assert written == 4
        assert destination.read_bytes() == b"01234567"

    def test_resume_is_refused_when_the_server_ignores_the_range(
        self, tmp_path, monkeypatch
    ) -> None:
        from app.models import manager as module
        from app.models.manager import ModelError, UrlFetcher

        destination = tmp_path / "model.bin.part"
        destination.write_bytes(b"0123")
        response = self._Response(200, b"01234567")
        monkeypatch.setattr(module, "open_download", lambda request, timeout: response)

        with pytest.raises(ModelError, match="resume range"):
            UrlFetcher().fetch("https://models.example/m.bin", destination, offset=4)
        assert destination.read_bytes() == b"0123"

    def test_transport_failure_is_reported_as_model_error(
        self, tmp_path, monkeypatch
    ) -> None:
        import urllib.error

        from app.models import manager as module
        from app.models.manager import ModelError, UrlFetcher

        def offline(request, timeout):
            raise urllib.error.URLError("network unreachable")

        monkeypatch.setattr(module, "open_download", offline)
        destination = tmp_path / "model.bin.part"
        with pytest.raises(ModelError, match="download failed.*network unreachable"):
            UrlFetcher().fetch("https://models.example/m.bin", destination)

    def test_disk_failure_is_reported_as_model_error(self, tmp_path, monkeypatch) -> None:
        from app.models import manager as module
        from app.models.manager import ModelError, UrlFetcher

        response = self._Response(200, b"payload")
        monkeypatch.setattr(module, "open_download", lambda request, timeout: response)
        # A directory cannot be opened for appending: must become ModelError.
        destination = tmp_path / "not-a-file"
        destination.mkdir()
        with pytest.raises(ModelError, match="download failed"):
            UrlFetcher().fetch("https://models.example/m.bin", destination)


def make_manager(tmp_path: Path, fetcher=None, catalog: ModelCatalog | None = None) -> ModelManager:
    return ModelManager(
        models_dir=tmp_path / "models",
        catalog=catalog or ModelCatalog((manifest(),)),
        fetcher=fetcher or FakeFetcher(),
    )


class TestCatalog:
    def test_manifest_rejects_bad_hash(self) -> None:
        with pytest.raises(CatalogError):
            manifest(sha256="abc")

    def test_manifest_rejects_wrong_typed_field(self) -> None:
        with pytest.raises(CatalogError):
            manifest(sha256="abc")
        with pytest.raises(CatalogError):
            manifest(size_bytes="not-a-number")

    def test_multi_file_manifest(self) -> None:
        from app.models.catalog import ModelFile

        files = (
            ModelFile("config.json", "https://models.example/config.json", "a" * 64, 10),
            ModelFile("weights.bin", "https://models.example/weights.bin", "b" * 64, 20),
        )
        document = manifest(files=files)
        restored = manifest_from_dict(document.to_dict())
        assert [item.path for item in restored.download_files] == [
            "config.json",
            "weights.bin",
        ]
        assert restored.total_bytes == 30
        with pytest.raises(CatalogError):
            ModelFile("../secret", "https://models.example/x", "a" * 64, 1)

    def test_manifest_rejects_unknown_category(self) -> None:
        with pytest.raises(CatalogError):
            manifest(category="magic")

    def test_catalog_queries(self) -> None:
        catalog = ModelCatalog(
            (
                manifest(),
                manifest("ocr.paddle", category="ocr", capabilities=["ocr.text"]),
            )
        )
        assert catalog.by_id("ocr.paddle").category == "ocr"
        assert [m.id for m in catalog.by_capability("vision.understanding")] == [
            "vision.qwen3-vl-8b"
        ]

    def test_load_catalog_from_json(self, tmp_path: Path) -> None:
        path = tmp_path / "catalog.json"
        path.write_text(
            '{"models": [{"id": "a", "name": "A", "category": "llm", "license": "MIT",'
            ' "source_url": "https://example/a.bin", "sha256": "' + "0" * 64 + '", "size_bytes": 10}]}',
            encoding="utf-8",
        )
        catalog = load_catalog(path)
        assert catalog.by_id("a").name == "A"

    def test_load_catalog_rejects_duplicates(self, tmp_path: Path) -> None:
        entry = (
            '{"id": "a", "name": "A", "category": "llm", "license": "MIT",'
            ' "source_url": "https://example/a.bin", "sha256": "' + "0" * 64 + '", "size_bytes": 10}'
        )
        path = tmp_path / "catalog.json"
        path.write_text('{"models": [' + entry + "," + entry + "]}", encoding="utf-8")
        with pytest.raises(CatalogError):
            load_catalog(path)

    def test_load_catalog_rejects_a_non_object_document(self, tmp_path: Path) -> None:
        # A top-level list used to raise AttributeError, which escaped main's
        # CatalogError fallback and aborted sidecar startup.
        path = tmp_path / "catalog.json"
        path.write_text('[{"id": "a"}]', encoding="utf-8")
        with pytest.raises(CatalogError):
            load_catalog(path)

    def test_load_catalog_rejects_a_non_object_model_entry(self, tmp_path: Path) -> None:
        # Same failure one level down: a string entry used to reach .get()
        # and raise AttributeError instead of CatalogError.
        path = tmp_path / "catalog.json"
        path.write_text('{"models": ["not-an-object"]}', encoding="utf-8")
        with pytest.raises(CatalogError):
            load_catalog(path)


class TestHardware:
    def test_detect_hardware_smoke(self) -> None:
        profile = detect_hardware()
        assert profile.cores >= 1
        assert profile.ram_gb >= 0.0
        assert any(runtime.name == "cuda" for runtime in profile.runtimes)

    def test_static_detection_is_cached(self, monkeypatch) -> None:
        from app.models import hardware

        calls = {"gpus": 0, "runtimes": 0}
        hardware.clear_hardware_cache()
        monkeypatch.setattr(
            hardware, "_detect_gpus", lambda: calls.__setitem__("gpus", calls["gpus"] + 1) or ()
        )
        monkeypatch.setattr(
            hardware,
            "detect_runtimes",
            lambda: calls.__setitem__("runtimes", calls["runtimes"] + 1) or (),
        )
        try:
            hardware.detect_hardware()
            hardware.detect_hardware()
            assert calls == {"gpus": 1, "runtimes": 1}
        finally:
            hardware.clear_hardware_cache()

    def test_runtime_discovery_uses_real_tools(self) -> None:
        from app.models.hardware import detect_runtimes

        def which(name: str) -> str | None:
            return {"nvidia-smi": "nvidia-smi"}.get(name)

        def run(command, **kwargs):
            import subprocess

            stdout = "572.16\n" if command[0] == "nvidia-smi" else ""
            return subprocess.CompletedProcess(command, 0, stdout, "")

        runtimes = {r.name: r for r in detect_runtimes(which=which, run=run, find_spec=lambda n: None)}
        assert runtimes["cuda"].available
        assert "572.16" in runtimes["cuda"].detail
        assert not runtimes["rocm"].available
        assert not runtimes["onnxruntime"].available

    def test_runtime_discovery_reports_onnx_providers(self) -> None:
        from types import SimpleNamespace

        from app.models.hardware import detect_runtimes

        fake = SimpleNamespace(get_available_providers=lambda: ["CPUExecutionProvider"])
        import sys as _sys

        _sys.modules.setdefault("onnxruntime", fake)  # type: ignore[arg-type]
        try:
            runtimes = {
                r.name: r
                for r in detect_runtimes(
                    which=lambda name: None,
                    run=lambda command, **kwargs: __import__("subprocess").CompletedProcess(
                        command, 0, "", ""
                    ),
                    find_spec=lambda name: object() if name == "onnxruntime" else None,
                )
            }
            assert runtimes["onnxruntime"].available
            assert "CPUExecutionProvider" in runtimes["onnxruntime"].detail
        finally:
            _sys.modules.pop("onnxruntime", None)

    def test_compatible_models_filters_by_ram_and_vram(self) -> None:
        hardware = HardwareProfile(
            cpu="test",
            cores=8,
            ram_gb=16.0,
            gpus=(GpuInfo(name="GPU", vram_gb=8.0, backend="cuda"),),
        )
        small = manifest("small", min_ram_gb=8.0, min_vram_gb=4.0)
        too_big = manifest("big", min_ram_gb=32.0, min_vram_gb=4.0)
        needs_gpu = manifest("gpu", min_ram_gb=8.0, min_vram_gb=16.0)

        ids = [m.id for m in compatible_models([small, too_big, needs_gpu], hardware)]
        assert ids == ["small"]


class TestModelManager:
    def test_install_downloads_verifies_and_indexes(self, tmp_path: Path) -> None:
        manager = make_manager(tmp_path)
        progress: list[tuple[int, int]] = []

        installed = manager.install("vision.qwen3-vl-8b", on_progress=lambda d, t: progress.append((d, t)))

        assert installed.path.exists()
        assert installed.path.read_bytes() == PAYLOAD
        assert manager.is_installed("vision.qwen3-vl-8b")
        assert manager.verify("vision.qwen3-vl-8b")
        assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))

    def test_second_install_is_a_no_op(self, tmp_path: Path) -> None:
        fetcher = FakeFetcher()
        manager = make_manager(tmp_path, fetcher=fetcher)
        manager.install("vision.qwen3-vl-8b")
        manager.install("vision.qwen3-vl-8b")
        assert fetcher.offsets == [0]

    def test_resume_uses_existing_partial_file(self, tmp_path: Path) -> None:
        fetcher = FakeFetcher()
        manager = make_manager(tmp_path, fetcher=fetcher)
        partial_dir = tmp_path / "models" / "vision.qwen3-vl-8b"
        partial_dir.mkdir(parents=True)
        (partial_dir / "model.bin.part").write_bytes(PAYLOAD[:100])

        manager.install("vision.qwen3-vl-8b")

        assert fetcher.offsets == [100]
        assert manager.verify("vision.qwen3-vl-8b")

    def test_checksum_mismatch_fails_and_cleans_partial(self, tmp_path: Path) -> None:
        # Same length, wrong content: must fail on the hash, not the size.
        corrupted = b"\x00" * len(PAYLOAD)
        manager = make_manager(tmp_path, fetcher=FakeFetcher(payload=corrupted))

        with pytest.raises(ChecksumError):
            manager.install("vision.qwen3-vl-8b")

        assert not manager.is_installed("vision.qwen3-vl-8b")
        assert not (tmp_path / "models" / "vision.qwen3-vl-8b" / "model.bin.part").exists()

    def test_incomplete_download_fails(self, tmp_path: Path) -> None:
        manager = make_manager(tmp_path, fetcher=FakeFetcher(truncate=True))
        with pytest.raises(ModelError):
            manager.install("vision.qwen3-vl-8b")

    def test_unknown_model_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ModelNotFoundError):
            make_manager(tmp_path).install("does.not.exist")

    def test_remove_deletes_file_and_index_entry(self, tmp_path: Path) -> None:
        manager = make_manager(tmp_path)
        installed = manager.install("vision.qwen3-vl-8b")
        manager.remove("vision.qwen3-vl-8b")

        assert not installed.path.exists()
        assert not manager.is_installed("vision.qwen3-vl-8b")
        assert manager.list_installed() == []

    def test_verify_detects_tampering(self, tmp_path: Path) -> None:
        manager = make_manager(tmp_path)
        installed = manager.install("vision.qwen3-vl-8b")
        installed.path.write_bytes(b"tampered")
        assert not manager.verify("vision.qwen3-vl-8b")

    def test_multi_file_install_verify_and_remove(self, tmp_path: Path) -> None:
        from app.models.catalog import ModelFile

        config = b'{"model":"x"}'
        weights = b"WEIGHTS" * 32
        files = (
            ModelFile("config.json", "https://models.example/config.json", hashlib.sha256(config).hexdigest(), len(config)),
            ModelFile("weights.bin", "https://models.example/weights.bin", hashlib.sha256(weights).hexdigest(), len(weights)),
        )
        catalog = ModelCatalog((manifest(files=files),))
        manager = make_manager(
            tmp_path,
            fetcher=MultiFetcher(
                {"https://models.example/config.json": config, "https://models.example/weights.bin": weights}
            ),
            catalog=catalog,
        )

        installed = manager.install("vision.qwen3-vl-8b")
        assert installed.size_bytes == len(config) + len(weights)
        assert manager.verify("vision.qwen3-vl-8b")
        assert (tmp_path / "models" / "vision.qwen3-vl-8b" / "config.json").read_bytes() == config

        manager.remove("vision.qwen3-vl-8b")
        assert not (tmp_path / "models" / "vision.qwen3-vl-8b").exists()

    def test_multi_file_checksum_failure_leaves_no_index_entry(self, tmp_path: Path) -> None:
        from app.models.catalog import ModelFile
        from app.models.manager import ChecksumError

        files = (
            ModelFile("config.json", "https://models.example/config.json", "a" * 64, 4),
            ModelFile("weights.bin", "https://models.example/weights.bin", "b" * 64, 4),
        )
        catalog = ModelCatalog((manifest(files=files),))
        manager = make_manager(
            tmp_path,
            fetcher=MultiFetcher(
                {
                    "https://models.example/config.json": b"aaaa",
                    "https://models.example/weights.bin": b"WRONG",
                }
            ),
            catalog=catalog,
        )
        with pytest.raises(ChecksumError):
            manager.install("vision.qwen3-vl-8b")
        assert not manager.is_installed("vision.qwen3-vl-8b")

    def test_malformed_index_record_is_a_model_error(self, tmp_path: Path) -> None:
        index = tmp_path / "models" / "index.json"
        index.parent.mkdir(parents=True)
        index.write_text('{"models": {"a": {"path": 123}}}', encoding="utf-8")
        with pytest.raises(ModelError):
            make_manager(tmp_path).list_installed()

    def test_non_object_index_is_a_model_error(self, tmp_path: Path) -> None:
        index = tmp_path / "models" / "index.json"
        index.parent.mkdir(parents=True)
        index.write_text("[]", encoding="utf-8")
        with pytest.raises(ModelError):
            make_manager(tmp_path).list_installed()

    def test_unsafe_model_id_is_rejected(self, tmp_path: Path) -> None:
        manager = make_manager(tmp_path)
        with pytest.raises(ModelError):
            manager.install("../evil")
        with pytest.raises(ModelError):
            manager.remove("../evil")
