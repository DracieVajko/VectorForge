"""Dataset Studio routes: create datasets, add pairs, export, training bundle."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException

from app.api.schemas import (
    DatasetCreateRequest,
    DatasetExportResponse,
    DatasetOut,
    DatasetSampleOut,
    DatasetSampleRequest,
    DatasetsResponse,
    DatasetSummaryOut,
    TrainingRequest,
    TrainingResponse,
)
from app.datasets.store import (
    DatasetNotFoundError,
    DatasetStore,
    DatasetValidationError,
)
from app.datasets.training import write_training_bundle
from app.engines.reconstruct import ReconstructionError, decode_base64_image


def _dataset_out(store: DatasetStore, dataset_id: str) -> DatasetOut:
    data = store.get(dataset_id)
    return DatasetOut(**data)


def register_dataset_routes(app: FastAPI, store: DatasetStore) -> None:
    @app.post("/api/v1/datasets", response_model=DatasetOut, status_code=201)
    def create_dataset(request: DatasetCreateRequest) -> DatasetOut:
        try:
            data = store.create(request.name, request.description)
        except DatasetValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return DatasetOut(**data)

    @app.get("/api/v1/datasets", response_model=DatasetsResponse)
    def list_datasets() -> DatasetsResponse:
        return DatasetsResponse(
            datasets=[DatasetSummaryOut(**item) for item in store.list()],
            warnings=store.load_warnings,
        )

    @app.get("/api/v1/datasets/{dataset_id}", response_model=DatasetOut)
    def get_dataset(dataset_id: str) -> DatasetOut:
        try:
            return _dataset_out(store, dataset_id)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/api/v1/datasets/{dataset_id}/samples",
        response_model=DatasetSampleOut,
        status_code=201,
    )
    def add_sample(dataset_id: str, request: DatasetSampleRequest) -> DatasetSampleOut:
        try:
            image = decode_base64_image(request.image)
            sample = store.add_sample(dataset_id, image, request.svg, request.prompt)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (DatasetValidationError, ReconstructionError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return DatasetSampleOut(**sample)

    @app.delete("/api/v1/datasets/{dataset_id}/samples/{sample_id}", status_code=204)
    def delete_sample(dataset_id: str, sample_id: str) -> None:
        try:
            store.delete_sample(dataset_id, sample_id)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/v1/datasets/{dataset_id}/export", response_model=DatasetExportResponse)
    def export_dataset(dataset_id: str) -> DatasetExportResponse:
        try:
            path, count = store.export_jsonl(dataset_id)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        rows: list[dict[str, Any]] = []
        try:
            rows = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ][:5]
        except OSError:
            rows = []
        return DatasetExportResponse(
            dataset_id=dataset_id, path=str(path), samples=count, rows=rows
        )

    @app.post(
        "/api/v1/datasets/{dataset_id}/training", response_model=TrainingResponse
    )
    def training_bundle(dataset_id: str, request: TrainingRequest) -> TrainingResponse:
        try:
            _path, count = store.export_jsonl(dataset_id)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if count == 0:
            raise HTTPException(status_code=422, detail="dataset has no samples to train on")
        try:
            bundle = write_training_bundle(
                store.directory(dataset_id),
                base_model=request.base_model,
                epochs=request.epochs,
                batch_size=request.batch_size,
                gradient_accumulation=request.gradient_accumulation,
                learning_rate=request.learning_rate,
                lora_r=request.lora_r,
                lora_alpha=request.lora_alpha,
                max_seq_length=request.max_seq_length,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return TrainingResponse(**bundle)

    @app.delete("/api/v1/datasets/{dataset_id}", status_code=204)
    def delete_dataset(dataset_id: str) -> None:
        try:
            store.delete(dataset_id)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
