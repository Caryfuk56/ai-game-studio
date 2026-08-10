"""Debug helpers for inserting asset production into existing test projects."""

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    RuntimeTaskStatus,
    WorkTaskRegistry,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.production_plan import (
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionTask,
)
from game_studio.domain.project import utc_now
from game_studio.services import messenger
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
    write_work_task_registry,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    delete_project_document,
    project_binary_exists,
    project_document_exists,
    read_production_plan_json,
    read_project_state,
    write_production_plan_json,
)
from game_studio.validation.production_plan import add_asset_production_workflow_task


def insert_asset_production_before_code_generation(
    project_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
) -> DirectorResult:
    """Insert asset production into an approved plan before code generation."""
    project = None
    try:
        project = read_project_state(project_id)
        registry = capability_registry or load_capability_registry()
        document = ProductionPlanDocument.model_validate_json(
            read_production_plan_json(project)
        )
        if document.approval_status is not ProductionPlanApprovalStatus.APPROVED:
            return _failure("Approve the production plan first.", project_id)
        _validate_visual_reference_ready(project)
        execution_state = read_execution_state(project)
        work_registry = read_work_task_registry(project)
        code_tasks = _code_workflow_tasks(document.plan.tasks)
        if not code_tasks:
            return _failure("No code_workflow task exists in the plan.", project_id)
        block_reason = _debug_insertion_block_reason(
            project,
            document.plan.tasks,
            work_registry,
            execution_state.active_work_task_id if execution_state else None,
        )
        if block_reason is not None:
            return _failure(block_reason, project_id)

        augmented_plan = add_asset_production_workflow_task(document.plan, registry)
        if augmented_plan == document.plan:
            return _failure(
                "Asset production is already present or cannot be inserted.",
                project_id,
            )

        code_task_ids = {task.id for task in code_tasks}
        cleaned_registry = _remove_ready_code_work_tasks(
            project,
            work_registry,
            code_task_ids,
        )
        now = utc_now()
        updated_document = document.model_copy(
            update={
                "version": document.version + 1,
                "plan": augmented_plan,
                "updated_at": now,
            }
        )
        write_production_plan_json(
            project,
            updated_document.model_dump_json(indent=2),
        )
        write_work_task_registry(project, cleaned_registry)
        if execution_state is not None:
            statuses = dict(execution_state.task_statuses)
            for task in augmented_plan.tasks:
                statuses.setdefault(task.id, RuntimeTaskStatus.PENDING)
            for task in code_tasks:
                if (
                    task.id in statuses
                    and statuses[task.id] is RuntimeTaskStatus.IN_PROGRESS
                ):
                    statuses[task.id] = RuntimeTaskStatus.PENDING
            write_execution_state(
                project,
                execution_state.model_copy(
                    update={
                        "production_plan_version": updated_document.version,
                        "workflow_status": DirectorWorkflowStatus.IDLE,
                        "task_statuses": statuses,
                        "active_work_task_id": None,
                        "updated_at": now,
                    }
                ),
            )
        director_result = start_director_cycle(
            project_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
        return director_result.model_copy(
            update={
                "messages": [
                    messenger.success(
                        "Debug asset-production task was inserted before "
                        "code generation."
                    ),
                    *director_result.messages,
                ]
            }
        )
    except (ProjectStorageError, ValueError) as error:
        return _failure(str(error) or error.__class__.__name__, project_id)


def _validate_visual_reference_ready(project) -> None:  # noqa: ANN001
    missing = []
    if not project_document_exists(project, "studio/visual-design.md"):
        missing.append("visual-design.md")
    if not project_binary_exists(project, "studio/visual-reference.png"):
        missing.append("visual-reference.png")
    if not project_document_exists(project, "studio/visual-reference.json"):
        missing.append("visual-reference.json")
    if missing:
        raise ProjectStorageError(
            "Asset production requires approved visual reference artifacts: "
            + ", ".join(missing)
        )


def _debug_insertion_block_reason(
    project,  # noqa: ANN001
    tasks: list[ProductionTask],
    work_registry: WorkTaskRegistry,
    active_work_task_id: str | None,
) -> str | None:
    if project_document_exists(project, "studio/playable-game-build.md"):
        return "Game generation has already started; debug insertion is blocked."
    code_task_ids = {task.id for task in _code_workflow_tasks(tasks)}
    active_entry = next(
        (entry for entry in work_registry.tasks if entry.id == active_work_task_id),
        None,
    )
    if (
        active_entry is not None
        and active_entry.source_task_id not in code_task_ids
        and active_entry.status is RuntimeTaskStatus.IN_PROGRESS
    ):
        return "A different work task is currently running."
    for entry in work_registry.tasks:
        if entry.source_task_id not in code_task_ids:
            continue
        if entry.status in {RuntimeTaskStatus.COMPLETED, RuntimeTaskStatus.FAILED}:
            return "Code workflow has already run; debug insertion is blocked."
        if entry.status is RuntimeTaskStatus.IN_PROGRESS:
            return "Code workflow is currently running; debug insertion is blocked."
    return None


def _remove_ready_code_work_tasks(
    project,  # noqa: ANN001
    registry: WorkTaskRegistry,
    code_task_ids: set[str],
) -> WorkTaskRegistry:
    kept = []
    for entry in registry.tasks:
        if (
            entry.source_task_id in code_task_ids
            and entry.status is RuntimeTaskStatus.READY
        ):
            delete_project_document(project, entry.task_file)
            continue
        kept.append(entry)
    return registry.model_copy(update={"tasks": kept})


def _code_workflow_tasks(tasks: list[ProductionTask]) -> list[ProductionTask]:
    return [task for task in tasks if "code_workflow" in task.recommended_capabilities]


def _failure(text: str, project_id: str | None) -> DirectorResult:
    return DirectorResult(
        success=False,
        status=DirectorWorkflowStatus.FAILED,
        project_id=project_id,
        messages=[messenger.error(text)],
        error_code=DirectorErrorCode.PRECONDITION_FAILED,
    )
