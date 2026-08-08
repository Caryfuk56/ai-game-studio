"""Domain contracts for production planning."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from game_studio.domain.project import UserMessage, utc_now


class ProductionTaskStatus(StrEnum):
    """Production task status values used by the high-level plan."""

    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


class ProductionPlanReviewStatus(StrEnum):
    """Reviewer-controlled production plan status."""

    PENDING = "pending"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"


class ProductionPlanApprovalStatus(StrEnum):
    """Human-controlled production plan approval status."""

    DRAFT = "draft"
    APPROVED = "approved"


class PlanReviewVerdict(StrEnum):
    """Structured project plan reviewer verdict."""

    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"


class PlanReviewSeverity(StrEnum):
    """Structured review finding severity."""

    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


class ProductionPlanningStatus(StrEnum):
    """Application-level production planning workflow status."""

    NOT_STARTED = "not_started"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    FAILED = "failed"


class ProductionPlanningErrorCode(StrEnum):
    """Production planning error categories."""

    PRECONDITION_FAILED = "precondition_failed"
    CAPABILITY_REGISTRY_ERROR = "capability_registry_error"
    PLANNER_ERROR = "planner_error"
    REVIEWER_ERROR = "reviewer_error"
    STORAGE_ERROR = "storage_error"
    GIT_ERROR = "git_error"
    MAX_REVISIONS_REACHED = "max_revisions_reached"
    NOT_FOUND = "not_found"
    LIFECYCLE_ERROR = "lifecycle_error"


class ProductionPlanProject(BaseModel):
    """Project summary inside a production plan."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=1200)


class ProductionMilestone(BaseModel):
    """High-level production milestone."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^M[0-9]{2}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=600)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=12)
    blocked_by: list[str] = Field(default_factory=list, max_length=20)
    status: ProductionTaskStatus = ProductionTaskStatus.PENDING


class ProductionTask(BaseModel):
    """One high-level production task."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^T[0-9]{2}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=800)
    recommended_capabilities: list[str] = Field(min_length=1, max_length=8)
    required_inputs: list[str] = Field(default_factory=list, max_length=12)
    outputs: list[str] = Field(min_length=1, max_length=12)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=12)
    blocked_by: list[str] = Field(default_factory=list, max_length=20)
    blocks: list[str] = Field(default_factory=list, max_length=20)
    milestone: str = Field(pattern=r"^M[0-9]{2}$")
    status: ProductionTaskStatus

    @field_validator(
        "recommended_capabilities",
        "required_inputs",
        "outputs",
        "acceptance_criteria",
        "blocked_by",
        "blocks",
    )
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Reject blank list items."""
        for item in value:
            if not item.strip():
                raise ValueError("Production task list items must not be blank.")
        return value


class ProductionRisk(BaseModel):
    """Meaningful production risk."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=r"^R[0-9]{2}$")
    description: str = Field(min_length=1, max_length=600)
    severity: str = Field(pattern=r"^(low|medium|high)$")
    mitigation: str = Field(min_length=1, max_length=600)


class ProductionPlan(BaseModel):
    """Structured high-level production plan."""

    model_config = ConfigDict(frozen=True)

    project: ProductionPlanProject
    milestones: list[ProductionMilestone] = Field(min_length=1, max_length=12)
    tasks: list[ProductionTask] = Field(min_length=1, max_length=40)
    risks: list[ProductionRisk] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def validate_plan_graph(self) -> "ProductionPlan":
        """Validate IDs, task dependencies, and initial readiness."""
        milestone_ids = [milestone.id for milestone in self.milestones]
        task_ids = [task.id for task in self.tasks]
        if len(milestone_ids) != len(set(milestone_ids)):
            raise ValueError("Milestone IDs must be unique.")
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("Task IDs must be unique.")

        milestone_set = set(milestone_ids)
        task_set = set(task_ids)
        task_by_id = {task.id: task for task in self.tasks}
        has_ready_task = False
        has_unblocked_task = False
        for task in self.tasks:
            if task.milestone not in milestone_set:
                raise ValueError(f"Unknown milestone reference: {task.milestone}.")
            unknown_dependencies = set(task.blocked_by) - task_set
            unknown_blocks = set(task.blocks) - task_set
            if unknown_dependencies or unknown_blocks:
                raise ValueError("Task dependency references must exist.")
            if not task.blocked_by:
                has_unblocked_task = True
                if task.status is ProductionTaskStatus.READY:
                    has_ready_task = True
            for dependency_id in task.blocked_by:
                if task.id not in task_by_id[dependency_id].blocks:
                    raise ValueError("Task dependency links must be symmetrical.")
            for blocked_id in task.blocks:
                if task.id not in task_by_id[blocked_id].blocked_by:
                    raise ValueError("Task dependency links must be symmetrical.")

        if has_unblocked_task and not has_ready_task:
            raise ValueError("At least one unblocked task must start ready.")
        return self

    def ensure_capabilities_available(self, available_names: set[str]) -> None:
        """Reject plans that reference unavailable capabilities."""
        missing = sorted(
            {
                capability
                for task in self.tasks
                for capability in task.recommended_capabilities
                if capability not in available_names
            }
        )
        if missing:
            raise ValueError(f"Unavailable capabilities in plan: {', '.join(missing)}.")


class PlanReviewFinding(BaseModel):
    """One structured project-plan review finding."""

    model_config = ConfigDict(frozen=True)

    severity: PlanReviewSeverity
    message: str = Field(min_length=1, max_length=800)


class PlanReviewResult(BaseModel):
    """Structured output from the project plan reviewer."""

    model_config = ConfigDict(frozen=True)

    verdict: PlanReviewVerdict
    summary: str = Field(min_length=1, max_length=1200)
    findings: list[PlanReviewFinding] = Field(default_factory=list, max_length=20)
    requested_changes: list[str] = Field(default_factory=list, max_length=12)


class ProductionPlanDocument(BaseModel):
    """Persisted production-plan artifact."""

    document_type: str = "production_plan"
    version: int = Field(default=1, ge=1)
    review_status: ProductionPlanReviewStatus
    approval_status: ProductionPlanApprovalStatus
    generating_agent: str = "project_planner"
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    approved_at: datetime | None = None
    plan: ProductionPlan
    review: PlanReviewResult


class ProductionPlanningResult(BaseModel):
    """Result returned by production-planning workflow operations."""

    success: bool
    status: ProductionPlanningStatus
    project_id: str | None = None
    project: Any | None = None
    document: ProductionPlanDocument | None = None
    messages: list[UserMessage] = Field(default_factory=list)
    error_code: ProductionPlanningErrorCode | None = None
