"""User settings and "what does this computer offer" routes."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from app.api.errors import ApiError
from app.engines.ocr import TesseractOcr
from app.engines.vectorize import find_cli_executable
from app.settings import SettingsStore, StoredSettings


class CapabilitiesResponse(BaseModel):
    ocr_available: bool
    geometry_core: bool
    data_dir: str


def register_settings_routes(
    app: FastAPI,
    store: SettingsStore,
    data_dir: Path,
    on_change: Callable[[], None],
) -> None:
    @app.get("/api/v1/settings", response_model=StoredSettings)
    def get_settings() -> StoredSettings:
        return store.current

    @app.put("/api/v1/settings", response_model=StoredSettings)
    def put_settings(settings: StoredSettings) -> StoredSettings:
        try:
            saved = store.save(settings)
        except OSError as exc:
            raise ApiError(500, "disk", f"settings could not be saved: {exc}") from exc
        on_change()
        return saved

    @app.get("/api/v1/capabilities", response_model=CapabilitiesResponse)
    def capabilities() -> CapabilitiesResponse:
        return CapabilitiesResponse(
            ocr_available=TesseractOcr().is_available(),
            geometry_core=find_cli_executable() is not None,
            data_dir=str(data_dir),
        )
