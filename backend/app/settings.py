"""User settings, stored as one JSON file in the application data folder.

``engine`` holds the settings the sidecar itself obeys; ``ui`` is the look and
behaviour of the desktop window, kept here so that it survives an update or a
cleared web view. The desktop shell reads ``engine.offline`` from the same file
before it looks for updates.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

SETTINGS_FILE = "settings.json"
MAX_UI_ENTRIES = 100
MAX_UI_TEXT = 200


class EngineSettings(BaseModel):
    """Settings enforced by the sidecar."""

    model_config = ConfigDict(extra="ignore")

    offline: bool = False
    ocr_enabled: bool = True
    ocr_min_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    job_retries: int = Field(default=1, ge=0, le=5)
    parallel_jobs: int = Field(default=1, ge=1, le=4)
    log_retention_days: int = Field(default=30, ge=1, le=365)
    request_log: bool = False


class StoredSettings(BaseModel):
    """The whole settings file. ``revision`` is the time of the last change."""

    model_config = ConfigDict(extra="ignore")

    revision: int = Field(default=0, ge=0)
    engine: EngineSettings = Field(default_factory=EngineSettings)
    ui: dict[str, bool | int | float | str] = Field(default_factory=dict)

    @field_validator("ui")
    @classmethod
    def _bounded(
        cls, value: dict[str, bool | int | float | str]
    ) -> dict[str, bool | int | float | str]:
        if len(value) > MAX_UI_ENTRIES:
            raise ValueError(f"at most {MAX_UI_ENTRIES} interface settings are allowed")
        for key, item in value.items():
            if len(key) > MAX_UI_TEXT or (isinstance(item, str) and len(item) > MAX_UI_TEXT):
                raise ValueError("interface setting is too long")
        return value


class SettingsStore:
    """Reads and writes the settings file; safe to use from several threads."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._current = self._read()

    def _read(self) -> StoredSettings:
        try:
            return StoredSettings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return StoredSettings()
        except (OSError, ValueError, ValidationError) as exc:
            # An unreadable file may have asked for offline mode, so stay
            # offline until the user saves settings again.
            logger.warning("settings file ignored: %s", exc)
            return StoredSettings(engine=EngineSettings(offline=True))

    @property
    def current(self) -> StoredSettings:
        return self._current

    @property
    def engine(self) -> EngineSettings:
        return self._current.engine

    def save(self, settings: StoredSettings) -> StoredSettings:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_name(self.path.name + ".tmp")
            temporary.write_text(
                json.dumps(settings.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.replace(temporary, self.path)
            self._current = settings
        return settings
