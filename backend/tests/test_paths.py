"""Central path and external-tool resolution tests."""

from __future__ import annotations

from pathlib import Path

from app import paths


def test_user_data_dir_override(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VECTORFORGE_USER_DATA_DIR", str(tmp_path / "appdata"))
    assert paths.user_data_dir() == tmp_path / "appdata"
    assert paths.logs_dir() == tmp_path / "appdata" / "logs"
    assert paths.logs_dir().is_dir()


def test_temp_dir_override(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VECTORFORGE_USER_DATA_DIR", str(tmp_path / "appdata"))
    monkeypatch.setenv("VECTORFORGE_TEMP_DIR", str(tmp_path / "custom-temp"))
    assert paths.temp_dir() == tmp_path / "custom-temp"
    assert paths.temp_dir().is_dir()


def test_tesseract_override(monkeypatch, tmp_path: Path) -> None:
    executable = tmp_path / "tesseract.exe"
    executable.write_bytes(b"stub")
    monkeypatch.setenv(paths.TESSERACT_ENV, str(executable))
    assert paths.find_tesseract() == str(executable)

    monkeypatch.setenv(paths.TESSERACT_ENV, str(tmp_path / "missing"))
    assert paths.find_tesseract() is None
