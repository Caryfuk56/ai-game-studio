"""Domain contracts for project creation and brief workflow."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BriefAnalysisStatus(StrEnum):
    """LLM-generated project brief analysis status."""

    NEEDS_CLARIFICATION = "needs_clarification"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class BriefApprovalStatus(StrEnum):
    """User-controlled project brief approval status."""

    DRAFT = "draft"
    APPROVED = "approved"


class ProjectStage(StrEnum):
    """Persisted project lifecycle stage."""

    BRIEF_DRAFT = "brief_draft"
    BRIEF_APPROVED = "brief_approved"
    PRODUCTION_PLAN_DRAFT = "production_plan_draft"
    PRODUCTION_PLAN_APPROVED = "production_plan_approved"
    PRODUCTION_PLANNING_FAILED = "production_planning_failed"
    REJECTED = "rejected"
    FAILED = "failed"


class DocumentType(StrEnum):
    """Supported persisted document types."""

    PROJECT_BRIEF = "project_brief"
    PRODUCTION_PLAN = "production_plan"


class MessageSource(StrEnum):
    """Source of a user-facing workflow message."""

    SYSTEM = "system"
    MESSENGER = "messenger"
    PROJECT_BRIEF_CREATOR = "project_brief_creator"
    PROJECT_PLANNER = "project_planner"
    PROJECT_PLAN_REVIEWER = "project_plan_reviewer"


class MessageType(StrEnum):
    """Type of a user-facing workflow message."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class WorkflowErrorCode(StrEnum):
    """Application-level project workflow error codes."""

    VALIDATION_ERROR = "validation_error"
    PROJECT_BRIEF_CREATOR_ERROR = "project_brief_creator_error"
    STORAGE_ERROR = "storage_error"
    GIT_ERROR = "git_error"
    MAX_REVISIONS_REACHED = "max_revisions_reached"
    NOT_FOUND = "not_found"
    LIFECYCLE_ERROR = "lifecycle_error"
    PRODUCTION_PLANNING_ERROR = "production_planning_error"


def utc_now() -> datetime:
    """Return the current UTC time."""
    return datetime.now(UTC)


class UserMessage(BaseModel):
    """User-facing event or status message."""

    model_config = ConfigDict(frozen=True)

    source: MessageSource
    type: MessageType
    text: str = Field(min_length=1, max_length=1000)
    created_at: datetime = Field(default_factory=utc_now)


class ProjectBriefCreatorResult(BaseModel):
    """Validated structured output from the Project Brief Creator."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, max_length=120)
    concept_summary: str = Field(min_length=1, max_length=1200)
    intended_player_experience: str = Field(min_length=1, max_length=1200)
    detected_requirements: list[str] = Field(default_factory=list, max_length=12)
    detected_constraints: list[str] = Field(default_factory=list, max_length=12)
    open_questions: list[str] = Field(default_factory=list, max_length=8)
    recommendations: list[str] = Field(default_factory=list, max_length=8)
    status: BriefAnalysisStatus
    status_reason: str = Field(min_length=1, max_length=800)

    @field_validator(
        "detected_requirements",
        "detected_constraints",
        "open_questions",
        "recommendations",
    )
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Validate compact list content for document rendering."""
        for item in value:
            if not item.strip():
                raise ValueError("List items must not be empty.")
            if len(item) > 300:
                raise ValueError("List items must be 300 characters or fewer.")
        return value


class ProjectDocumentPaths(BaseModel):
    """Relative document paths inside a project workspace."""

    model_config = ConfigDict(frozen=True)

    brief: str = "studio/project-brief.md"
    production_plan: str = "studio/production-plan.json"


class ProjectBriefDocumentState(BaseModel):
    """Persisted metadata for the Project Brief document."""

    document_type: DocumentType = DocumentType.PROJECT_BRIEF
    path: str = "studio/project-brief.md"
    version: int = Field(default=1, ge=1)
    analysis_status: BriefAnalysisStatus
    approval_status: BriefApprovalStatus = BriefApprovalStatus.DRAFT
    generating_agent: str = "project_brief_creator"
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None


class ProjectProductionPlanDocumentState(BaseModel):
    """Persisted metadata for the Production Plan document."""

    document_type: DocumentType = DocumentType.PRODUCTION_PLAN
    path: str = "studio/production-plan.json"
    version: int = Field(default=1, ge=1)
    review_status: str
    approval_status: str
    generating_agent: str = "project_planner"
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None


class ProjectState(BaseModel):
    """Persisted project state stored in project.json."""

    project_id: str
    title: str = Field(min_length=1, max_length=120)
    directory_name: str = Field(min_length=1, max_length=255)
    original_user_request: str = Field(min_length=1, max_length=4000)
    user_feedback: list[str] = Field(default_factory=list)
    current_stage: ProjectStage
    project_brief: ProjectBriefDocumentState
    production_plan: ProjectProductionPlanDocumentState | None = None
    current_project_brief_result: ProjectBriefCreatorResult | None = None
    document_paths: ProjectDocumentPaths = Field(default_factory=ProjectDocumentPaths)
    revision_attempts: int = Field(ge=0)
    messages: list[UserMessage] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ProjectRegistryEntry(BaseModel):
    """Project summary stored in the central registry."""

    project_id: str
    title: str = Field(min_length=1, max_length=120)
    workspace: str
    current_stage: ProjectStage
    created_at: datetime
    updated_at: datetime


class ProjectRegistry(BaseModel):
    """Central project registry."""

    projects: list[ProjectRegistryEntry] = Field(default_factory=list)


class ProjectIssue(BaseModel):
    """Non-fatal issue found while listing or opening projects."""

    project_id: str | None = None
    message: str


class ProjectWorkflowResult(BaseModel):
    """Result from project workflow operations."""

    success: bool
    project: ProjectState | None = None
    brief_markdown: str | None = None
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: WorkflowErrorCode | None = None


class ProjectOpenResult(BaseModel):
    """Result from opening an existing project."""

    success: bool
    project: ProjectState | None = None
    brief_markdown: str | None = None
    production_plan_json: str | None = None
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: WorkflowErrorCode | None = None


class ProjectListResult(BaseModel):
    """Project registry listing result."""

    entries: list[ProjectRegistryEntry] = Field(default_factory=list)
    messages: list[UserMessage] = Field(default_factory=list)
    issues: list[ProjectIssue] = Field(default_factory=list)
