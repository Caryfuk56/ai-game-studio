"""Domain contracts for individual visual asset production."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from game_studio.domain.project import utc_now
from game_studio.domain.visual_reference import GraphicPromptResult, GraphicQaResult


class AssetManifestStatus(StrEnum):
    """Overall status of visual asset production."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"
    FAILED = "failed"


class AssetTaskStatus(StrEnum):
    """Runtime status for one generated visual asset."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"
    FAILED = "failed"


class AssetApprovalSource(StrEnum):
    """Who approved a generated visual asset."""

    GRAPHIC_QA = "graphic_qa"
    HUMAN = "human"


class AssetType(StrEnum):
    """Supported individual raster asset types."""

    SPRITE = "sprite"
    ICON = "icon"
    BACKGROUND = "background"
    UI_IMAGE = "ui_image"
    TEXTURE = "texture"
    REFERENCE_DETAIL = "reference_detail"


class AssetAttempt(BaseModel):
    """Persisted metadata for one asset-generation attempt."""

    model_config = ConfigDict(frozen=True)

    attempt: int = Field(ge=1, le=20)
    candidate_path: str = Field(min_length=1, max_length=300)
    prompt_result: GraphicPromptResult
    qa_result: GraphicQaResult | None = None
    model_id: str = Field(min_length=1, max_length=120)
    created_at: datetime = Field(default_factory=utc_now)


class AssetTask(BaseModel):
    """One individual visual asset requested by the approved design."""

    id: str = Field(pattern=r"^ASSET-[0-9]{3}$")
    name: str = Field(min_length=1, max_length=120)
    type: AssetType
    description: str = Field(min_length=1, max_length=1200)
    purpose: str = Field(min_length=1, max_length=800)
    output_path: str = Field(min_length=1, max_length=300)
    requirements: list[str] = Field(default_factory=list, max_length=20)
    reference_required: bool = True
    status: AssetTaskStatus = AssetTaskStatus.PENDING
    attempts: int = Field(default=0, ge=0, le=20)
    max_regenerations: int = Field(default=2, ge=0, le=10)
    latest_candidate_path: str | None = Field(default=None, max_length=300)
    approved_path: str | None = Field(default=None, max_length=300)
    prompt_result: GraphicPromptResult | None = None
    last_qa_result: GraphicQaResult | None = None
    approval_source: AssetApprovalSource | None = None
    model_id: str | None = Field(default=None, max_length=120)
    human_correction_prompt: str | None = Field(default=None, max_length=2000)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("requirements")
    @classmethod
    def validate_requirements(cls, value: list[str]) -> list[str]:
        """Reject blank requirement strings."""
        for item in value:
            if not item.strip():
                raise ValueError("Asset requirements must not be blank.")
        return value


class AssetManifest(BaseModel):
    """Source of truth for individual visual asset production."""

    document_type: str = "asset_manifest"
    version: int = Field(default=1, ge=1)
    project_id: str = Field(min_length=1)
    work_task_id: str = Field(min_length=1)
    source_task_id: str = Field(min_length=1)
    status: AssetManifestStatus = AssetManifestStatus.PENDING
    style_reference_path: str = Field(
        default="studio/visual-reference.png",
        max_length=300,
    )
    style_reference_metadata_path: str = Field(
        default="studio/visual-reference.json",
        max_length=300,
    )
    assets: list[AssetTask] = Field(default_factory=list, max_length=40)
    last_error: str | None = Field(default=None, max_length=1000)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class RawAssetTask(BaseModel):
    """LLM-facing asset task proposal before path normalization."""

    id: str
    name: str
    type: str
    description: str
    purpose: str
    output_path: str | None = None
    output_name_hint: str | None = None
    requirements: list[str] = Field(default_factory=list)
    reference_required: bool = True


class RawAssetManifest(BaseModel):
    """LLM-facing asset manifest proposal."""

    assets: list[RawAssetTask] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AssetProductionErrorCode(StrEnum):
    """Asset-production workflow error categories."""

    PRECONDITION_FAILED = "precondition_failed"
    MANIFEST_ERROR = "manifest_error"
    PROMPT_WRITER_ERROR = "prompt_writer_error"
    IMAGE_GENERATION_ERROR = "image_generation_error"
    GRAPHIC_QA_ERROR = "graphic_qa_error"
    STORAGE_ERROR = "storage_error"
    CAPABILITY_ERROR = "capability_error"
