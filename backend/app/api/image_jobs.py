"""Background jobs that turn pictures into vector artwork."""

from __future__ import annotations

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field, ValidationError

from app import __version__
from app.api.errors import ApiError
from app.api.job_routes import job_out
from app.api.reconstruct_routes import run_reconstruction
from app.api.schemas import JobOut, ReconstructRequest
from app.core.engine import EngineContext, EngineResult
from app.core.registry import EngineMetadata, EngineRegistry
from app.engines.reconstruct import ReconstructionError, decode_base64_image
from app.jobs.manager import JobManager, JobValidationError
from app.settings import EngineSettings

SOURCE_FILE = "source.img"


class ImageJobRequest(BaseModel):
    image: str = Field(description="data:image/png;base64,... or raw base64")
    name: str = Field(min_length=1, max_length=200)
    options: dict[str, Any] = Field(
        default_factory=dict, description="fields of ReconstructRequest without the image"
    )


class ImageToVectorEngine:
    """Reconstructs the picture stored next to the job."""

    id = "image.to_vector"
    version = __version__

    def __init__(self, jobs_dir: str | Path, settings: Callable[[], EngineSettings]) -> None:
        self.jobs_dir = Path(jobs_dir)
        self.settings = settings
        self.capabilities = {"vector.color", "vector.mono"}

    def get_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {"options": {"type": "object"}}}

    async def initialize(self, config: dict[str, Any]) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def execute(self, context: EngineContext, params: dict[str, Any]) -> EngineResult:
        # The job id comes from the job manager, never from the request.
        source = self.jobs_dir / context.job_id / SOURCE_FILE
        if not source.is_file():
            raise ValueError("this job has no stored picture")
        request = ReconstructRequest(
            image=base64.b64encode(source.read_bytes()).decode(), **params.get("options", {})
        )
        result = run_reconstruction(request, self.settings())
        return EngineResult(
            success=True,
            output=result.model_dump(),
            metrics={"layers": len(result.layers), "shapes": result.summary.get("total", 0)},
        )


def register_image_jobs(
    app: FastAPI,
    manager: JobManager,
    settings: Callable[[], EngineSettings],
) -> None:
    @app.post("/api/v1/jobs/image", response_model=JobOut, status_code=202)
    def create_image_job(request: ImageJobRequest) -> JobOut:
        try:
            image = decode_base64_image(request.image)
            ReconstructRequest(image="", **request.options)  # reject bad options now
            record = manager.create(
                {
                    "id": "image-to-vector",
                    "name": request.name,
                    "nodes": [
                        {
                            "id": "reconstruct",
                            "engine": ImageToVectorEngine.id,
                            "params": {"options": request.options},
                            "max_attempts": settings().job_retries + 1,
                        }
                    ],
                },
                files={SOURCE_FILE: image},
            )
        except ReconstructionError as exc:
            raise ApiError(422, "image_unreadable", str(exc)) from exc
        except (JobValidationError, ValidationError, TypeError) as exc:
            raise ApiError(422, "invalid", str(exc)) from exc
        return job_out(manager, record)


def register_image_engine(
    registry: EngineRegistry, jobs_dir: str | Path, settings: Callable[[], EngineSettings]
) -> None:
    if registry.get(ImageToVectorEngine.id) is None:
        registry.register(
            ImageToVectorEngine(jobs_dir, settings),
            EngineMetadata(
                id=ImageToVectorEngine.id,
                category="geometry",
                capabilities=["vector.color", "vector.mono"],
            ),
        )
