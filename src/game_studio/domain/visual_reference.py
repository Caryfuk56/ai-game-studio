"""Domain contracts for visual reference generation."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from game_studio.domain.project import UserMessage, utc_now


class VisualReferenceStatus(StrEnum):
    """Visual reference workflow status values."""

    NOT_REQUIRED = "not_required"
    RUNNING = "running"
    APPROVED = "approved"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"
    FAILED = "failed"


class VisualReferenceErrorCode(StrEnum):
    """Visual reference workflow error categories."""

    PRECONDITION_FAILED = "precondition_failed"
    PROMPT_WRITER_ERROR = "prompt_writer_error"
    IMAGE_GENERATION_ERROR = "image_generation_error"
    GRAPHIC_QA_ERROR = "graphic_qa_error"
    STORAGE_ERROR = "storage_error"
    CAPABILITY_ERROR = "capability_error"
    DIRECTOR_ERROR = "director_error"


class GraphicQaVerdict(StrEnum):
    """Graphic QA verdict values."""

    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    FAILED = "failed"


class GraphicQaSeverity(StrEnum):
    """Graphic QA finding severities."""

    CRITICAL = "critical"
    MAJOR = "major"
    MEDIUM = "medium"
    MINOR = "minor"


class VisualAssetRequirementDecision(BaseModel):
    """Decision about whether the project needs a generated visual reference."""

    model_config = ConfigDict(frozen=True)

    required: bool
    reason: str = Field(min_length=1, max_length=1200)
    recommended_reference_type: str = Field(default="style_reference", max_length=80)
    warnings: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("warnings")
    @classmethod
    def validate_warnings(cls, value: list[str]) -> list[str]:
        """Reject blank warning strings."""
        for item in value:
            if not item.strip():
                raise ValueError("Warnings must not be blank.")
        return value


class GraphicPromptResult(BaseModel):
    """Structured prompt produced for image generation."""

    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, max_length=6000)
    negative_prompt: str | None = Field(default=None, max_length=2000)
    aspect_ratio: str = Field(default="1:1", max_length=12)
    image_size: str = Field(default="1K", max_length=8)
    intended_use: str = Field(default="visual_reference", max_length=120)
    visual_consistency_notes: list[str] = Field(default_factory=list, max_length=12)
    warnings: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("visual_consistency_notes", "warnings")
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Reject blank list items."""
        for item in value:
            if not item.strip():
                raise ValueError("Graphic prompt list items must not be blank.")
        return value


class ImageGenerationRequest(BaseModel):
    """Trusted request for one image-generation attempt."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    model_id: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=6000)
    negative_prompt: str | None = Field(default=None, max_length=2000)
    aspect_ratio: str = Field(default="1:1", max_length=12)
    image_size: str = Field(default="1K", max_length=8)
    reference_image_bytes: bytes | None = None
    reference_image_mime_type: str | None = Field(default=None, max_length=80)
    reference_image_path: str | None = Field(default=None, max_length=300)
    reference_required: bool = False


class ImageGenerationResult(BaseModel):
    """Generated image bytes and provider metadata."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    image_bytes: bytes = Field(min_length=1)
    mime_type: str = Field(default="image/png", max_length=80)
    model_id: str = Field(min_length=1, max_length=120)
    provider: str = Field(default="gemini", max_length=80)
    warnings: list[str] = Field(default_factory=list, max_length=10)


class GraphicQaFinding(BaseModel):
    """One finding from Graphic QA."""

    model_config = ConfigDict(frozen=True)

    severity: GraphicQaSeverity
    message: str = Field(min_length=1, max_length=800)
    suggested_correction: str | None = Field(default=None, max_length=800)


class GraphicQaResult(BaseModel):
    """Structured Graphic QA result."""

    model_config = ConfigDict(frozen=True)

    verdict: GraphicQaVerdict
    summary: str = Field(min_length=1, max_length=1200)
    findings: list[GraphicQaFinding] = Field(default_factory=list, max_length=20)
    requested_corrections: list[str] = Field(default_factory=list, max_length=12)


class VisualReferenceWorkflowState(BaseModel):
    """Persisted resumable visual-reference workflow state."""

    document_type: str = "visual_reference_state"
    version: int = Field(default=1, ge=1)
    project_id: str = Field(min_length=1)
    work_task_id: str = Field(min_length=1)
    source_task_id: str = Field(min_length=1)
    status: VisualReferenceStatus
    attempts: int = Field(default=0, ge=0, le=20)
    max_regenerations: int = Field(default=2, ge=0, le=10)
    image_model: str = Field(min_length=1, max_length=120)
    requirement_decision: VisualAssetRequirementDecision | None = None
    prompt_result: GraphicPromptResult | None = None
    latest_candidate_path: str | None = Field(default=None, max_length=300)
    approved_image_path: str | None = Field(default=None, max_length=300)
    metadata_path: str | None = Field(default=None, max_length=300)
    last_qa_result: GraphicQaResult | None = None
    last_error: str | None = Field(default=None, max_length=1000)
    human_correction_prompt: str | None = Field(default=None, max_length=2000)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class VisualReferenceWorkflowResult(BaseModel):
    """Result returned by visual-reference workflow operations."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    success: bool
    status: VisualReferenceStatus
    project_id: str | None = None
    state: VisualReferenceWorkflowState | None = None
    output_files: list[str] = Field(default_factory=list)
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: VisualReferenceErrorCode | None = None
