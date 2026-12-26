"""Typed schemas for the sidecar HTTP surface (docs/15).

These models are the API contract: FastAPI publishes them in the OpenAPI
schema, and the desktop TypeScript client is generated from that schema
instead of being maintained by hand.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class EngineInfo(BaseModel):
    id: str
    category: str
    capabilities: list[str]
    local: bool
    requires_model: bool
    version: str


class EnginesResponse(BaseModel):
    engines: list[EngineInfo]


class GpuInfoOut(BaseModel):
    name: str
    vram_gb: float
    backend: str


class RuntimeInfoOut(BaseModel):
    name: str
    available: bool
    detail: str = ""


class HardwareResponse(BaseModel):
    cpu: str
    cores: int
    ram_gb: float
    gpus: list[GpuInfoOut]
    npu: bool
    storage_free_gb: float
    max_vram_gb: float
    runtimes: list[RuntimeInfoOut] = []


class ModelEntryOut(BaseModel):
    id: str
    name: str
    category: str
    capabilities: list[str]
    license: str
    size_bytes: int
    min_ram_gb: float
    min_vram_gb: float
    description: str
    files: list[dict[str, Any]] = Field(default_factory=list)


class InstalledModelOut(BaseModel):
    id: str
    path: str
    sha256: str
    size_bytes: int
    installed_at: str


class ModelsResponse(BaseModel):
    available: list[ModelEntryOut]
    compatible: list[str]
    installed: list[InstalledModelOut]
    installed_error: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ProviderRouteOut(BaseModel):
    capability: str
    primary: str
    fallback: str | None = None
    require_user_approval: bool


class ProvidersResponse(BaseModel):
    routes: list[ProviderRouteOut]
    disabled: list[str]
    warnings: list[str] = Field(default_factory=list)


class WorkflowValidationResponse(BaseModel):
    valid: bool
    id: str
    mode: str
    order: list[str]


class ProjectCreateRequest(BaseModel):
    name: str = ""


class ProjectCreatedResponse(BaseModel):
    project_id: str
    name: str


class ProjectSummaryOut(BaseModel):
    project_id: str
    name: str
    updated_at: str
    object_count: int


class ProjectsResponse(BaseModel):
    projects: list[ProjectSummaryOut]


class SaveProjectResponse(BaseModel):
    saved: bool
    path: str


class ManualRequest(BaseModel):
    brand_name: str | None = None
    tagline: str = ""


class ProjectObjectOut(BaseModel):
    """One editable object with its known fields typed and unknown ones kept."""

    model_config = ConfigDict(extra="allow")

    object_id: str
    type: str
    name: str = ""
    parent_id: str | None = None
    geometry: dict[str, Any] = Field(default_factory=dict)
    style: dict[str, Any] = Field(default_factory=dict)
    transform: list[float] = Field(default_factory=lambda: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    z_index: int = 0
    locked: bool = False
    visible: bool = True
    source_region_id: str | None = None
    confidence: float | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)


class ProjectRelationshipOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    relationship_id: str
    type: str
    source_id: str
    target_id: str
    confidence: float = 0.0
    origin: str = "ai"
    confirmed: bool = False
    evidence: str = ""


class ProjectConstraintOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    constraint_id: str
    type: str
    object_ids: list[str] = Field(default_factory=list)
    strength: str = "soft"
    parameters: dict[str, Any] = Field(default_factory=dict)
    weight: float = 1.0
    origin: str = "user"
    status: str = "proposed"
    created_at: str = ""


class ProjectDocumentOut(BaseModel):
    """Editable project document.

    Unknown fields are preserved (``extra="allow"``) so newer documents keep
    their data when saved by an older sidecar (docs/08 section 10). Known
    fields are typed so the generated client has a real shape for the app's
    central resource.
    """

    model_config = ConfigDict(extra="allow")

    project_id: str
    name: str = ""
    objects: list[ProjectObjectOut] = Field(default_factory=list)
    relationships: list[ProjectRelationshipOut] = Field(default_factory=list)
    constraints: list[ProjectConstraintOut] = Field(default_factory=list)
    annotations: list[dict[str, Any]] = Field(default_factory=list)


class ExportFormatOut(BaseModel):
    format: str
    media_type: str
    extension: str


class ExportFormatsResponse(BaseModel):
    formats: list[ExportFormatOut]
    profiles: list[str]


# Option groups of ReconstructRequest, enforced per mode. Sending a knob from
# the other group is rejected (422) instead of being silently ignored.
_MONO_ONLY_FIELDS = frozenset(
    {
        "threshold",
        "invert",
        "polygon_max_vertices",
        "fit_curves",
        "bezier_error",
        "fill",
        "fill_color",
    }
)
_COLOR_ONLY_FIELDS = frozenset(
    {
        "colors",
        "min_area_ratio",
        "merge_distance",
        "transparent_background",
        "gradients",
        "centerline",
        "centerline_max_width",
        "denoise",
        "ocr_text",
        "min_color_share",
        "font_family",
    }
)


class ReconstructRequest(BaseModel):
    """Image payload as a data URL or raw base64 string.

    ``mode="mono"`` (default) accepts the mono options: threshold, invert,
    polygon_max_vertices, fit_curves, bezier_error, fill, fill_color.
    ``mode="color"`` accepts the colour options: colors, min_area_ratio,
    merge_distance, transparent_background, gradients, centerline,
    centerline_max_width, denoise, ocr_text, min_color_share, font_family.
    ``image``, ``max_side``, ``min_area``, ``simplify_tolerance``, ``tolerance``,
    ``corner_threshold`` and ``smoothing`` apply to both. A field from the
    other group is rejected with 422 rather than silently ignored.
    """

    image: str = Field(description="data:image/png;base64,... or raw base64")
    mode: str = Field(
        default="mono",
        description="mono = one binary mask; color = quantize into colour layers",
    )
    colors: int = Field(
        default=16,
        ge=0,
        le=64,
        description="colour layers in color mode; 0 chooses the palette size automatically",
    )
    threshold: int = Field(default=128, ge=0, le=255)
    invert: bool | None = Field(
        default=None,
        description="None detects the background automatically; set explicitly to override",
    )
    max_side: int = Field(default=2048, ge=64, le=4096)
    min_area: float = Field(
        default=20.0,
        ge=0.0,
        description="smallest region to keep, in square pixels; color mode uses it only when sent",
    )
    min_area_ratio: float = Field(default=0.00001, ge=0.0, le=0.5)
    simplify_tolerance: float = Field(default=0.0, ge=0.0)
    tolerance: float = Field(default=0.75, ge=0.0)
    polygon_max_vertices: int = Field(default=12, ge=3, le=64)
    fit_curves: bool = True
    bezier_error: float = Field(default=1.25, ge=0.01)
    corner_threshold: float = Field(
        default=0.766044,
        ge=-1.0,
        le=1.0,
        description=(
            "cosine threshold for corner splitting; 0.766 keeps turns above 40 "
            "degrees hard (right angles and acute corners), lower values smooth them"
        ),
    )
    merge_distance: int = Field(
        default=12, ge=0, le=255, description="colours closer than this merge in color mode"
    )
    transparent_background: bool = Field(
        default=False,
        description="cut the detected background out instead of painting it",
    )
    gradients: bool = Field(
        default=True,
        description="paint a fitted gradient background instead of one flat colour",
    )
    centerline: bool = Field(
        default=False,
        description="trace thin layers as stroked centerlines instead of filled outlines",
    )
    centerline_max_width: float = Field(
        default=0.04,
        ge=0.001,
        le=0.5,
        description="maximum estimated stroke width as a fraction of the longest side",
    )
    denoise: int = Field(default=3, ge=0, le=9, description="median filter size, 0 disables")
    smoothing: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=(
            "0 keeps every detail, 0.5 is the tuned default, 1 merges colours and "
            "smooths curves aggressively"
        ),
    )
    ocr_text: bool = Field(
        default=False,
        description="replace small ordinary text with the closest installed font instead of tracing it",
    )
    min_color_share: float = Field(
        default=0.002,
        ge=0.0,
        le=0.5,
        description="rare colour entries below this share are folded into a nearby colour",
    )
    font_family: str | None = Field(
        default=None,
        description="installed font family to use for OCR text replacement instead of visual matching",
    )
    fill: bool = Field(
        default=False,
        description="Merge shapes into one compound path with even-odd holes and fill it",
    )
    fill_color: str = "#111111"


    @model_validator(mode="after")
    def _reject_fields_for_other_mode(self) -> ReconstructRequest:
        if self.mode not in ("mono", "color"):
            return self
        wrong_group = _MONO_ONLY_FIELDS if self.mode == "color" else _COLOR_ONLY_FIELDS
        wrong_names = "mono-only" if self.mode == "color" else "color-only"
        extra = sorted(self.model_fields_set & wrong_group)
        if extra:
            raise ValueError(
                f"fields {extra} are {wrong_names} and cannot be used with mode={self.mode!r}"
            )
        return self


class ReconstructedShape(BaseModel):
    method: str
    points: int
    svg: str


class ColorLayerOut(BaseModel):
    color: str
    pixels: int
    rings: int
    shapes: int
    path_data: str = ""
    fill: str = ""
    defs: str = ""
    element: str = ""


class ReconstructResponse(BaseModel):
    svg: str
    width: int
    height: int
    contour_count: int
    summary: dict[str, int]
    shapes: list[ReconstructedShape] = []
    mode: str = "mono"
    layers: list[ColorLayerOut] = []
    background: str = ""
    text: str = Field(default="", description="real <text> elements that replaced lettering")


class OcrRequest(BaseModel):
    """Image payload plus optional candidate fonts for matching."""

    image: str = Field(description="data:image/png;base64,... or raw base64")
    fonts: list[str] = Field(
        default_factory=list, description="candidate font file paths to rank per region"
    )


class OcrFontOut(BaseModel):
    path: str
    score: float


class OcrRegionOut(BaseModel):
    text: str
    x: int
    y: int
    width: int
    height: int
    confidence: float
    plain_text: bool = False
    fonts: list[OcrFontOut] = []


class OcrResponse(BaseModel):
    regions: list[OcrRegionOut]


class JobCreateRequest(BaseModel):
    workflow: dict[str, Any]
    project_id: str = "project"


class JobApproveRequest(BaseModel):
    approve: bool


class JobProgressOut(BaseModel):
    completed: int = 0
    failed: int = 0
    skipped: int = 0
    total: int = 0


class JobNodeOut(BaseModel):
    status: str = "pending"
    attempts: int = 0
    error: str | None = None
    result: dict[str, Any] | None = None


class JobSummaryOut(BaseModel):
    id: str
    project_id: str
    workflow_id: str = ""
    name: str = ""
    status: str
    pending_approval: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str
    event_count: int = 0
    progress: JobProgressOut = Field(default_factory=JobProgressOut)


class JobOut(BaseModel):
    id: str
    project_id: str
    workflow_id: str = ""
    name: str = ""
    status: str
    definition: dict[str, Any]
    nodes: dict[str, JobNodeOut] = Field(default_factory=dict)
    pending_approval: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str
    event_count: int = 0
    progress: JobProgressOut = Field(default_factory=JobProgressOut)


class JobListResponse(BaseModel):
    jobs: list[JobSummaryOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class JobEventsResponse(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list)
    next_after: int = 0


class DatasetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class DatasetSampleRequest(BaseModel):
    image: str = Field(description="data:image/png;base64,... or raw base64")
    svg: str = Field(min_length=1, max_length=8 * 1024 * 1024)
    prompt: str = Field(min_length=1, max_length=2000)


class DatasetSampleOut(BaseModel):
    id: str
    image: str
    svg: str
    prompt: str
    width: int
    height: int
    created_at: str


class DatasetSummaryOut(BaseModel):
    id: str
    name: str
    description: str = ""
    samples: int = 0
    created_at: str
    updated_at: str


class DatasetOut(BaseModel):
    id: str
    name: str
    description: str = ""
    samples: list[DatasetSampleOut] = Field(default_factory=list)
    created_at: str
    updated_at: str


class DatasetsResponse(BaseModel):
    datasets: list[DatasetSummaryOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DatasetExportResponse(BaseModel):
    dataset_id: str
    path: str
    samples: int
    rows: list[dict[str, Any]] = Field(default_factory=list)


class TrainingRequest(BaseModel):
    base_model: str = Field(default="unsloth/Qwen2.5-VL-7B-Instruct", max_length=200)
    epochs: int = Field(default=1, ge=1, le=50)
    batch_size: int = Field(default=1, ge=1, le=32)
    gradient_accumulation: int = Field(default=4, ge=1, le=64)
    learning_rate: float = Field(default=2e-4, ge=1e-6, le=1e-1)
    lora_r: int = Field(default=16, ge=1, le=256)
    lora_alpha: int = Field(default=32, ge=1, le=512)
    max_seq_length: int = Field(default=8192, ge=512, le=131072)


class TrainingResponse(BaseModel):
    config_path: str
    script_path: str
    requirements_path: str
    config: dict[str, Any]
