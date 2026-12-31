"""Settings > Remove temporary files: measure, then clean on request."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from fastapi import FastAPI

from app.api.errors import ApiError
from app.tempclean import clean, measure

# A scratch folder this young may belong to an OCR or reconstruction request
# that is running right now; it is left alone and removed later.
IN_USE_SECONDS = 5 * 60


def register_temp_routes(
    app: FastAPI, folders: Mapping[str, Path], busy: Callable[[], bool]
) -> None:
    @app.get("/api/v1/temp")
    def temp_size() -> dict[str, object]:
        return {**measure(**folders).to_dict(), "busy": busy()}

    @app.post("/api/v1/temp/clean")
    def temp_clean() -> dict[str, int]:
        if busy():
            raise ApiError(409, "task_running", "a task is running")
        return clean(**folders, older_than=IN_USE_SECONDS).to_dict()
