"""Application service for production planning."""

from collections.abc import Callable
from pathlib import Path

from game_studio.config.llm import get_google_api_key
from game_studio.config.project import MAX_PRODUCTION_PLAN_REVIEW_ATTEMPTS
from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.production_plan import (
    PlanReviewResult,
    PlanReviewSeverity,
    PlanReviewVerdict,
    ProductionPlan,
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanningErrorCode,
    ProductionPlanningResult,
    ProductionPlanningStatus,
    ProductionPlanReviewStatus,
)
from game_studio.domain.project import (
    BriefApprovalStatus,
    ProjectProductionPlanDocumentState,
    ProjectRegistryEntry,
    ProjectStage,
    ProjectState,
    utc_now,
)
from game_studio.graph.production_planning import production_planning_thread_id
from game_studio.services import messenger
from game_studio.services.capability_registry import (
    CapabilityRegistryError,
    load_capability_registry,
    validate_required_production_planning_capabilities,
)
from game_studio.services.git import (
    GitCommandResult,
    commit_all,
    is_clean,
    repository_exists,
)
from game_studio.services.production_planner import (
    ProductionPlannerError,
    run_project_planner,
)
from game_studio.services.project_plan_reviewer import (
    ProjectPlanReviewerError,
    run_project_plan_reviewer,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    append_project_log,
    read_brief_markdown,
    read_production_plan_json,
    read_project_path,
    read_project_state,
    upsert_registry_entry,
    write_production_plan_json,
    write_project_document,
    write_project_state,
)

ProjectPlannerCallable = Callable[
    [str, CapabilityRegistry, ProductionPlan | None, PlanReviewResult | None],
    ProductionPlan,
]
ProjectPlanReviewerCallable = Callable[
    [str, ProductionPlan, CapabilityRegistry],
    PlanReviewResult,
]
GitCheckCallable = Callable[[Path], GitCommandResult]
GitCommitCallable = Callable[[Path, str], GitCommandResult]

PRODUCTION_PLAN_COMMIT_MESSAGE = "Approve production plan"
PROJECT_DIARY_PATH = "studio/implementation-diary.md"


def start_production_planning(
    project_id: str,
    *,
    planner: ProjectPlannerCallable | None = None,
    reviewer: ProjectPlanReviewerCallable | None = None,
    capability_registry: CapabilityRegistry | None = None,
    model_selection: LlmModelSelection | None = None,
    git_repository_check: GitCheckCallable | None = None,
    git_clean_check: GitCheckCallable | None = None,
    max_review_iterations: int = MAX_PRODUCTION_PLAN_REVIEW_ATTEMPTS,
) -> ProductionPlanningResult:
    """Create a reviewed production-plan draft and wait for human approval."""
    project: ProjectState | None = None
    try:
        project = read_project_state(project_id)
        precondition = _validate_start_preconditions(
            project=project,
            planner=planner,
            reviewer=reviewer,
            git_repository_check=git_repository_check,
            git_clean_check=git_clean_check,
        )
        if precondition is not None:
            return precondition

        registry = capability_registry or load_capability_registry()
        validate_required_production_planning_capabilities(registry)
        brief_markdown = read_brief_markdown(project)
        messages = [
            *project.messages,
            messenger.progress("Project Brief sent for production planning."),
            messenger.progress("Creating production plan..."),
        ]

        plan: ProductionPlan | None = None
        review: PlanReviewResult | None = None
        for _iteration in range(max_review_iterations):
            plan = _call_planner(
                planner,
                brief_markdown,
                registry,
                plan,
                review,
                model_selection,
            )
            messages.append(messenger.progress("Reviewing production plan..."))
            review = _call_reviewer(
                reviewer,
                brief_markdown,
                plan,
                registry,
                model_selection,
            )
            if _review_allows_human_approval(review):
                document = _production_plan_document(
                    plan=plan,
                    review=review,
                    review_status=ProductionPlanReviewStatus.APPROVED,
                    approval_status=ProductionPlanApprovalStatus.DRAFT,
                )
                updated_project = _persist_production_plan_state(
                    project,
                    document,
                    ProjectStage.PRODUCTION_PLAN_DRAFT,
                    [
                        *messages,
                        messenger.approval_required(
                            "Production plan is ready for your approval."
                        ),
                    ],
                )
                _write_checkpoint_marker(updated_project)
                return ProductionPlanningResult(
                    success=True,
                    status=ProductionPlanningStatus.WAITING_FOR_APPROVAL,
                    project_id=project.project_id,
                    project=updated_project,
                    document=document,
                    messages=updated_project.messages,
                )
            messages.append(
                messenger.warning(
                    "Reviewer requested changes. Revising production plan..."
                )
            )

        if plan is not None and review is not None:
            document = _production_plan_document(
                plan=plan,
                review=review,
                review_status=ProductionPlanReviewStatus.CHANGES_REQUESTED,
                approval_status=ProductionPlanApprovalStatus.DRAFT,
            )
            updated_project = _persist_production_plan_state(
                project,
                document,
                ProjectStage.PRODUCTION_PLANNING_FAILED,
                [
                    *messages,
                    messenger.error(
                        "Production planning failed after the maximum number "
                        "of review attempts."
                    ),
                ],
            )
            return ProductionPlanningResult(
                success=False,
                status=ProductionPlanningStatus.FAILED,
                project_id=project.project_id,
                project=updated_project,
                document=document,
                messages=updated_project.messages,
                error_code=ProductionPlanningErrorCode.MAX_REVISIONS_REACHED,
            )
        return _failure(
            "Production planning failed before a plan could be created.",
            ProductionPlanningErrorCode.PLANNER_ERROR,
            project=project,
            operation="start_production_planning",
        )
    except CapabilityRegistryError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.CAPABILITY_REGISTRY_ERROR,
            project=project,
            operation="start_production_planning",
        )
    except ProductionPlannerError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.PLANNER_ERROR,
            project=project,
            operation="start_production_planning",
        )
    except ProjectPlanReviewerError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.REVIEWER_ERROR,
            project=project,
            operation="start_production_planning",
        )
    except ProjectStorageError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.STORAGE_ERROR,
            project=project,
            operation="start_production_planning",
        )
    except (RuntimeError, ValueError) as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.PRECONDITION_FAILED,
            project=project,
            operation="start_production_planning",
        )


def approve_production_plan(
    project_id: str,
    *,
    git_commit: GitCommitCallable | None = None,
) -> ProductionPlanningResult:
    """Approve and commit the reviewed production plan."""
    project: ProjectState | None = None
    try:
        project = read_project_state(project_id)
        if project.production_plan is None:
            return _failure(
                "No production plan is ready for approval.",
                ProductionPlanningErrorCode.LIFECYCLE_ERROR,
                project=project,
            )
        document = ProductionPlanDocument.model_validate_json(
            read_production_plan_json(project)
        )
        if document.approval_status is ProductionPlanApprovalStatus.APPROVED:
            return ProductionPlanningResult(
                success=True,
                status=ProductionPlanningStatus.APPROVED,
                project_id=project.project_id,
                project=project,
                document=document,
                messages=[
                    messenger.info("Production plan is already approved."),
                ],
            )
        if document.review_status is not ProductionPlanReviewStatus.APPROVED:
            return _failure(
                "Only reviewed production plans can be approved.",
                ProductionPlanningErrorCode.LIFECYCLE_ERROR,
                project=project,
            )

        now = utc_now()
        approved_document = document.model_copy(
            update={
                "approval_status": ProductionPlanApprovalStatus.APPROVED,
                "updated_at": now,
                "approved_at": now,
            }
        )
        approved_project = project.model_copy(
            update={
                "current_stage": ProjectStage.PRODUCTION_PLAN_APPROVED,
                "production_plan": project.production_plan.model_copy(
                    update={
                        "approval_status": approved_document.approval_status.value,
                        "updated_at": now,
                        "approved_at": now,
                    }
                ),
                "messages": [
                    *project.messages,
                    messenger.success("Production plan approved and committed."),
                ],
                "updated_at": now,
            }
        )
        _persist_approved_plan_and_diary(approved_project, approved_document)
        git_result = (git_commit or commit_all)(
            read_project_path(approved_project),
            PRODUCTION_PLAN_COMMIT_MESSAGE,
        )
        if not git_result.success:
            _persist_production_plan_state(
                project,
                document,
                project.current_stage,
                project.messages,
            )
            return _failure(
                _git_error_text(git_result),
                ProductionPlanningErrorCode.GIT_ERROR,
                project=project,
                document=document,
                operation="approve_production_plan",
            )
    except ProjectStorageError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.STORAGE_ERROR,
            project=project,
            operation="approve_production_plan",
        )
    except ValueError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.LIFECYCLE_ERROR,
            project=project,
            operation="approve_production_plan",
        )

    return ProductionPlanningResult(
        success=True,
        status=ProductionPlanningStatus.APPROVED,
        project_id=approved_project.project_id,
        project=approved_project,
        document=approved_document,
        messages=approved_project.messages,
    )


def open_production_plan(project_id: str) -> ProductionPlanningResult:
    """Open a persisted production plan if one exists."""
    try:
        project = read_project_state(project_id)
        if project.production_plan is None:
            return ProductionPlanningResult(
                success=False,
                status=ProductionPlanningStatus.NOT_STARTED,
                project_id=project.project_id,
                project=project,
                messages=[],
                error_code=ProductionPlanningErrorCode.NOT_FOUND,
            )
        document = ProductionPlanDocument.model_validate_json(
            read_production_plan_json(project)
        )
    except ProjectStorageError as error:
        return _failure(_safe_error_text(error), ProductionPlanningErrorCode.NOT_FOUND)
    except ValueError as error:
        return _failure(
            _safe_error_text(error),
            ProductionPlanningErrorCode.STORAGE_ERROR,
        )

    return ProductionPlanningResult(
        success=True,
        status=ProductionPlanningStatus.APPROVED
        if document.approval_status is ProductionPlanApprovalStatus.APPROVED
        else ProductionPlanningStatus.WAITING_FOR_APPROVAL,
        project_id=project.project_id,
        project=project,
        document=document,
        messages=project.messages,
    )


def _validate_start_preconditions(
    *,
    project: ProjectState,
    planner: ProjectPlannerCallable | None,
    reviewer: ProjectPlanReviewerCallable | None,
    git_repository_check: GitCheckCallable | None,
    git_clean_check: GitCheckCallable | None,
) -> ProductionPlanningResult | None:
    if project.project_brief.approval_status is not BriefApprovalStatus.APPROVED:
        return _failure(
            "Approve the Project Brief before sending it to production planning.",
            ProductionPlanningErrorCode.PRECONDITION_FAILED,
            project=project,
            operation="start_production_planning",
        )
    if project.production_plan is not None:
        return _failure(
            "A production plan already exists for this project.",
            ProductionPlanningErrorCode.LIFECYCLE_ERROR,
            project=project,
            operation="start_production_planning",
        )
    if (planner is None or reviewer is None) and get_google_api_key() is None:
        return _failure(
            "GOOGLE_API_KEY is not configured.",
            ProductionPlanningErrorCode.PRECONDITION_FAILED,
            project=project,
            operation="start_production_planning",
        )
    project_path = read_project_path(project)
    repository_result = (git_repository_check or repository_exists)(project_path)
    if not repository_result.success:
        return _failure(
            _git_error_text(repository_result),
            ProductionPlanningErrorCode.GIT_ERROR,
            project=project,
            operation="start_production_planning",
        )
    clean_result = (git_clean_check or is_clean)(project_path)
    if not clean_result.success:
        return _failure(
            _git_error_text(clean_result),
            ProductionPlanningErrorCode.GIT_ERROR,
            project=project,
            operation="start_production_planning",
        )
    return None


def _call_planner(
    planner: ProjectPlannerCallable | None,
    brief_markdown: str,
    registry: CapabilityRegistry,
    previous_plan: ProductionPlan | None,
    review_result: PlanReviewResult | None,
    model_selection: LlmModelSelection | None,
) -> ProductionPlan:
    if planner is not None:
        plan = planner(brief_markdown, registry, previous_plan, review_result)
        plan.ensure_capabilities_available(registry.available_names())
        return plan
    return run_project_planner(
        brief_markdown=brief_markdown,
        capability_registry=registry,
        previous_plan=previous_plan,
        review_result=review_result,
        model_selection=model_selection,
    )


def _call_reviewer(
    reviewer: ProjectPlanReviewerCallable | None,
    brief_markdown: str,
    plan: ProductionPlan,
    registry: CapabilityRegistry,
    model_selection: LlmModelSelection | None,
) -> PlanReviewResult:
    if reviewer is not None:
        return reviewer(brief_markdown, plan, registry)
    return run_project_plan_reviewer(
        brief_markdown=brief_markdown,
        production_plan=plan,
        capability_registry=registry,
        model_selection=model_selection,
    )


def _review_allows_human_approval(review: PlanReviewResult) -> bool:
    if review.verdict is PlanReviewVerdict.APPROVED:
        return True
    blocking = {
        PlanReviewSeverity.CRITICAL,
        PlanReviewSeverity.MAJOR,
    }
    return not any(finding.severity in blocking for finding in review.findings)


def _production_plan_document(
    *,
    plan: ProductionPlan,
    review: PlanReviewResult,
    review_status: ProductionPlanReviewStatus,
    approval_status: ProductionPlanApprovalStatus,
) -> ProductionPlanDocument:
    now = utc_now()
    return ProductionPlanDocument(
        review_status=review_status,
        approval_status=approval_status,
        created_at=now,
        updated_at=now,
        plan=plan,
        review=review,
    )


def _persist_production_plan_state(
    project: ProjectState,
    document: ProductionPlanDocument,
    stage: ProjectStage,
    messages,
) -> ProjectState:  # noqa: ANN001
    now = utc_now()
    created_at = document.created_at
    if project.production_plan is not None:
        created_at = project.production_plan.created_at
    updated_project = project.model_copy(
        update={
            "current_stage": stage,
            "production_plan": ProjectProductionPlanDocumentState(
                path=project.document_paths.production_plan,
                version=document.version,
                review_status=document.review_status.value,
                approval_status=document.approval_status.value,
                created_at=created_at,
                updated_at=now,
                approved_at=document.approved_at,
            ),
            "messages": messages,
            "updated_at": now,
        }
    )
    write_production_plan_json(
        updated_project,
        document.model_dump_json(indent=2),
    )
    write_project_state(updated_project)
    _upsert_registry(updated_project)
    return updated_project


def _persist_approved_plan_and_diary(
    project: ProjectState,
    document: ProductionPlanDocument,
) -> None:
    write_production_plan_json(project, document.model_dump_json(indent=2))
    _append_project_diary(project)
    write_project_state(project)
    _upsert_registry(project)


def _append_project_diary(project: ProjectState) -> None:
    try:
        current = read_production_plan_json(
            project.model_copy(
                update={
                    "document_paths": project.document_paths.model_copy(
                        update={"production_plan": PROJECT_DIARY_PATH}
                    )
                }
            )
        )
    except ProjectStorageError:
        current = ""
    entry = (
        "- Production plan created and reviewed successfully. "
        "Project is ready to start production.\n"
    )
    write_project_document(project, PROJECT_DIARY_PATH, current + entry)


def _write_checkpoint_marker(project: ProjectState) -> None:
    marker = (
        f"thread_id: {production_planning_thread_id(project.project_id)}\n"
        "status: waiting_for_approval\n"
    )
    write_project_document(project, "studio/production-planning-checkpoint.txt", marker)


def _upsert_registry(project: ProjectState) -> None:
    upsert_registry_entry(
        ProjectRegistryEntry(
            project_id=project.project_id,
            title=project.title,
            workspace=str(read_project_path(project)),
            current_stage=project.current_stage,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
    )


def _failure(
    text: str,
    error_code: ProductionPlanningErrorCode,
    project: ProjectState | None = None,
    document: ProductionPlanDocument | None = None,
    operation: str = "production_planning",
) -> ProductionPlanningResult:
    message = messenger.error(text)
    if project is not None:
        _append_failure_log(project, operation, error_code, text)
    return ProductionPlanningResult(
        success=False,
        status=ProductionPlanningStatus.FAILED,
        project_id=project.project_id if project else None,
        project=project,
        document=document,
        messages=[message],
        error_code=error_code,
    )


def _append_failure_log(
    project: ProjectState,
    operation: str,
    error_code: ProductionPlanningErrorCode,
    text: str,
) -> None:
    try:
        append_project_log(
            project,
            "production-planning.log",
            (
                f"{utc_now().isoformat()} "
                f"operation={operation} "
                f"status=failed "
                f"error_code={error_code.value} "
                f"message={text}\n"
            ),
        )
    except ProjectStorageError:
        # The original workflow error is more important than a logging failure.
        return


def _safe_error_text(error: Exception) -> str:
    if isinstance(error, RuntimeError) and "GOOGLE_API_KEY" in str(error):
        return "GOOGLE_API_KEY is not configured."
    return str(error) or error.__class__.__name__


def _git_error_text(result: GitCommandResult) -> str:
    detail = result.stderr.strip() or result.stdout.strip() or "Git command failed."
    return f"Git failed while running {' '.join(result.command)}: {detail}"
