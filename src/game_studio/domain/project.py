"""Domain contracts for project creation and brief workflow."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BriefStatus(StrEnum):
    """Director project brief acceptance status."""

    NEEDS_CLARIFICATION = "needs_clarification"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class ProjectStatus(StrEnum):
    """Persisted project workflow status."""

    DRAFT = "draft"
    NEEDS_CLARIFICATION = "needs_clarification"
    BRIEF_ACCEPTED = "brief_accepted"
    REJECTED = "rejected"
    FAILED = "failed"


class MessageSource(StrEnum):
    """Source of a user-facing workflow message."""

    SYSTEM = "system"
    DIRECTOR = "director"


class MessageType(StrEnum):
    """Type of a user-facing workflow message."""

    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class WorkflowErrorCode(StrEnum):
    """Application-level project workflow error codes."""

    VALIDATION_ERROR = "validation_error"
    DIRECTOR_ERROR = "director_error"
    STORAGE_ERROR = "storage_error"
    MAX_REVISIONS_REACHED = "max_revisions_reached"
    NOT_FOUND = "not_found"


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


class DirectorBriefResult(BaseModel):
    """Validated structured output from the Director."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, max_length=120)
    concept_summary: str = Field(min_length=1, max_length=1200)
    intended_player_experience: str = Field(min_length=1, max_length=1200)
    detected_requirements: list[str] = Field(default_factory=list, max_length=12)
    detected_constraints: list[str] = Field(default_factory=list, max_length=12)
    open_questions: list[str] = Field(default_factory=list, max_length=8)
    recommendations: list[str] = Field(default_factory=list, max_length=8)
    status: BriefStatus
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


class ProjectState(BaseModel):
    """Persisted project state stored in project.json."""

    project_id: str
    title: str = Field(min_length=1, max_length=120)
    original_user_request: str = Field(min_length=1, max_length=4000)
    user_feedback: list[str] = Field(default_factory=list)
    brief_status: BriefStatus
    project_status: ProjectStatus
    current_director_result: DirectorBriefResult | None = None
    document_paths: ProjectDocumentPaths = Field(default_factory=ProjectDocumentPaths)
    revision_attempts: int = Field(ge=0)
    messages: list[UserMessage] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ProjectRegistryEntry(BaseModel):
    """Project summary stored in the central registry."""

    project_id: str
    title: str = Field(min_length=1, max_length=120)
    status: ProjectStatus
    directory_name: str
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
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: WorkflowErrorCode | None = None


class ProjectListResult(BaseModel):
    """Project registry listing result."""

    entries: list[ProjectRegistryEntry] = Field(default_factory=list)
    messages: list[UserMessage] = Field(default_factory=list)
    issues: list[ProjectIssue] = Field(default_factory=list)
