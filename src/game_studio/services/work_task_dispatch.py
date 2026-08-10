"""Dispatch active work tasks to the correct executor."""

from game_studio.domain.capabilities import CapabilityRegistry, CapabilityType
from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorWorkflowStatus,
    WorkTaskExecutionResult,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.services import messenger
from game_studio.services.asset_production_workflow import (
    start_asset_production_workflow,
)
from game_studio.services.capability_registry import (
    CapabilityRegistryError,
    load_capability_registry,
)
from game_studio.services.code_workflow import start_code_workflow
from game_studio.services.director_storage import (
    read_work_task_registry,
    read_work_task_spec,
)
from game_studio.services.project_storage import ProjectStorageError, read_project_state
from game_studio.services.qa_workflow import start_qa_workflow
from game_studio.services.visual_reference_workflow import (
    start_visual_reference_workflow,
)
from game_studio.services.work_task_execution import execute_work_task
from game_studio.services.work_task_rerun import prepare_work_task_rerun


def execute_active_work_task(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
) -> WorkTaskExecutionResult:
    """Execute one active work task using the capability registry."""
    try:
        registry = capability_registry or load_capability_registry()
        project = read_project_state(project_id)
        work_registry = read_work_task_registry(project)
        entry = next(
            (task for task in work_registry.tasks if task.id == work_task_id),
            None,
        )
        if entry is None:
            return _unsupported("Work task was not found.", project_id)
        spec = read_work_task_spec(project, entry)
        capability = registry.require(spec.assigned_capability)
    except (ProjectStorageError, CapabilityRegistryError, ValueError) as error:
        return _unsupported(str(error) or error.__class__.__name__, project_id)

    if capability.type is CapabilityType.AGENT:
        return execute_work_task(
            project_id,
            work_task_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
    if (
        capability.type is CapabilityType.WORKFLOW
        and capability.name == "visual_reference_workflow"
    ):
        return start_visual_reference_workflow(
            project_id,
            work_task_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
    if (
        capability.type is CapabilityType.WORKFLOW
        and capability.name == "asset_production_workflow"
    ):
        return start_asset_production_workflow(
            project_id,
            work_task_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
    if (
        capability.type is CapabilityType.WORKFLOW
        and capability.name == "code_workflow"
    ):
        return start_code_workflow(
            project_id,
            work_task_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
    if capability.type is CapabilityType.WORKFLOW and capability.name == "qa_workflow":
        return start_qa_workflow(
            project_id,
            work_task_id,
            model_selection=model_selection,
            capability_registry=registry,
        )
    return _unsupported(
        (
            f"Capability {capability.name} ({capability.type.value}) is assigned "
            f"to work task {work_task_id}, but the work-task dispatcher has no "
            "executor implementation for it."
        ),
        project_id,
    )


def rerun_work_task(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
) -> WorkTaskExecutionResult:
    """Prepare and immediately execute a completed stored work task."""
    prepared = prepare_work_task_rerun(project_id, work_task_id)
    if not prepared.success:
        return prepared
    executed = execute_active_work_task(
        project_id,
        work_task_id,
        model_selection=model_selection,
        capability_registry=capability_registry,
    )
    return executed.model_copy(
        update={"messages": [*prepared.messages, *executed.messages]}
    )


def _unsupported(text: str, project_id: str | None) -> WorkTaskExecutionResult:
    return WorkTaskExecutionResult(
        success=False,
        status=DirectorWorkflowStatus.FAILED,
        project_id=project_id,
        messages=[messenger.error(text)],
        error_code=DirectorErrorCode.CAPABILITY_ERROR,
    )
