"""Domain contracts for Director runtime orchestration."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from game_studio.domain.project import ProjectState, UserMessage, utc_now


class RuntimeTaskStatus(StrEnum):
    """Runtime task status values owned by the Director."""

    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"


class WorkTaskComplexity(StrEnum):
    """Task Writer complexity estimate values."""

    TRIVIAL = "trivial"
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class DirectorWorkflowStatus(StrEnum):
    """Application-level Director workflow status."""

    IDLE = "idle"
    WAITING_FOR_WORK = "waiting_for_work"
    BLOCKED = "blocked"
    FAILED = "failed"
    COMPLETED = "completed"
    PAUSED = "paused"
    WAITING_FOR_HUMAN_REVIEW = "waiting_for_human_review"


class DirectorErrorCode(StrEnum):
    """Director workflow error categories."""

    PRECONDITION_FAILED = "precondition_failed"
    NOT_FOUND = "not_found"
    INTERNAL_ERROR = "internal_error"
    CAPABILITY_ERROR = "capability_error"
    NO_EXECUTABLE_TASK = "no_executable_task"
    CONTEXT_ERROR = "context_error"
    SUMMARIZER_ERROR = "summarizer_error"
    TASK_WRITER_ERROR = "task_writer_error"
    EXECUTION_ERROR = "execution_error"
    REVIEW_ERROR = "review_error"
    STORAGE_ERROR = "storage_error"


class WorkTaskReviewSeverity(StrEnum):
    """Review finding severity for work-task artifacts."""

    CRITICAL = "critical"
    MAJOR = "major"
    MEDIUM = "medium"
    MINOR = "minor"


class WorkTaskReviewVerdict(StrEnum):
    """Review verdict for a generated work-task artifact."""

    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"


class WorkTaskReviewFinding(BaseModel):
    """One generic work-task review finding."""

    model_config = ConfigDict(frozen=True)

    severity: WorkTaskReviewSeverity
    message: str = Field(min_length=1, max_length=800)
    suggested_correction: str | None = Field(default=None, max_length=800)


class WorkTaskReviewResult(BaseModel):
    """Generic review result for a generated work-task artifact."""

    model_config = ConfigDict(frozen=True)

    verdict: WorkTaskReviewVerdict
    summary: str = Field(min_length=1, max_length=1200)
    findings: list[WorkTaskReviewFinding] = Field(default_factory=list, max_length=20)
    requested_corrections: list[str] = Field(default_factory=list, max_length=12)


class ExecutionState(BaseModel):
    """Runtime source of truth for production task execution state."""

    document_type: str = "execution_state"
    version: int = Field(default=1, ge=1)
    project_id: str = Field(min_length=1)
    production_plan_version: int = Field(ge=1)
    workflow_status: DirectorWorkflowStatus = DirectorWorkflowStatus.IDLE
    task_statuses: dict[str, RuntimeTaskStatus] = Field(default_factory=dict)
    selected_task_id: str | None = None
    active_work_task_id: str | None = None
    paused: bool = False
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class WorkTaskRegistryEntry(BaseModel):
    """Lightweight metadata for one prepared work task."""

    id: str = Field(pattern=r"^WT-[0-9]{3}$")
    source_task_id: str = Field(pattern=r"^T[0-9]{2}$")
    assigned_capability: str = Field(min_length=1, max_length=80)
    status: RuntimeTaskStatus = RuntimeTaskStatus.READY
    task_file: str = Field(min_length=1, max_length=300)
    review_attempts: int = Field(default=0, ge=0, le=20)
    output_files: list[str] = Field(default_factory=list, max_length=80)
    last_review: WorkTaskReviewResult | None = None
    last_error: str | None = Field(default=None, max_length=1000)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class WorkTaskRegistry(BaseModel):
    """Registry of prepared work tasks."""

    document_type: str = "work_task_registry"
    version: int = Field(default=1, ge=1)
    tasks: list[WorkTaskRegistryEntry] = Field(default_factory=list)


class ContextArtifact(BaseModel):
    """One selected project artifact included in Director context."""

    name: str = Field(min_length=1, max_length=120)
    path: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=60000)


class SelectedTaskContext(BaseModel):
    """Bounded context selected for one production task."""

    production_task_id: str = Field(pattern=r"^T[0-9]{2}$")
    production_task_name: str = Field(min_length=1, max_length=120)
    assigned_capability: str = Field(min_length=1, max_length=80)
    capability_description: str = Field(min_length=1, max_length=1000)
    project_brief_markdown: str = Field(min_length=1, max_length=60000)
    artifacts: list[ContextArtifact] = Field(default_factory=list, max_length=12)


class ContextSummary(BaseModel):
    """Structured context summary used by the task writer."""

    concise_summary: str = Field(min_length=1, max_length=3000)
    preserved_requirements: list[str] = Field(default_factory=list, max_length=20)
    preserved_constraints: list[str] = Field(default_factory=list, max_length=20)
    referenced_artifacts: list[str] = Field(default_factory=list, max_length=20)
    warnings: list[str] = Field(default_factory=list, max_length=10)

    @field_validator(
        "preserved_requirements",
        "preserved_constraints",
        "referenced_artifacts",
        "warnings",
    )
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Reject blank summary list items."""
        for item in value:
            if not item.strip():
                raise ValueError("Context summary list items must not be blank.")
        return value


class WorkTaskSpec(BaseModel):
    """Detailed work-task specification generated for an execution capability."""

    id: str = Field(pattern=r"^WT-[0-9]{3}$")
    title: str = Field(min_length=1, max_length=160)
    source_task_id: str = Field(pattern=r"^T[0-9]{2}$")
    assigned_capability: str = Field(min_length=1, max_length=80)
    goal: str = Field(min_length=1, max_length=1000)
    summary: str = Field(min_length=1, max_length=3000)
    instructions: list[str] = Field(min_length=1, max_length=20)
    required_inputs: list[str] = Field(default_factory=list, max_length=12)
    expected_outputs: list[str] = Field(min_length=1, max_length=12)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=12)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    estimated_complexity: WorkTaskComplexity
    estimated_effort: int = Field(ge=1, le=10)
    warnings: list[str] = Field(default_factory=list, max_length=10)

    @field_validator(
        "instructions",
        "required_inputs",
        "expected_outputs",
        "acceptance_criteria",
        "constraints",
        "warnings",
    )
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Reject blank work-task list items."""
        for item in value:
            if not item.strip():
                raise ValueError("Work-task list items must not be blank.")
        return value


class CapabilityExecutionArtifactResult(BaseModel):
    """Structured result returned by an analytical agent capability."""

    artifact_markdown: str = Field(min_length=1, max_length=40000)
    summary: str = Field(min_length=1, max_length=1200)
    warnings: list[str] = Field(default_factory=list, max_length=10)


class WorkTaskExecutionResult(BaseModel):
    """Result returned by work-task execution."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    success: bool
    status: DirectorWorkflowStatus
    project_id: str | None = None
    project: ProjectState | None = None
    execution_state: ExecutionState | None = None
    work_task: WorkTaskRegistryEntry | None = None
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: DirectorErrorCode | None = None


class DirectorResult(BaseModel):
    """Result returned by one Director scheduling cycle."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    success: bool
    status: DirectorWorkflowStatus
    project_id: str | None = None
    project: ProjectState | None = None
    execution_state: ExecutionState | None = None
    work_task: WorkTaskRegistryEntry | None = None
    work_task_spec: WorkTaskSpec | None = None
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: DirectorErrorCode | None = None
