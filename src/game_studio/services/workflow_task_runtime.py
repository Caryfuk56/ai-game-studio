"""Shared runtime helpers for deterministic workflow capability executors."""

from collections.abc import Callable
from dataclasses import dataclass

from game_studio.domain.capabilities import CapabilityRegistry, CapabilityType
from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
    WorkTaskRegistryEntry,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.project import ProjectState, utc_now
from game_studio.services import messenger
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    append_project_diary,
    find_work_task_entry,
    read_execution_state,
    read_work_task_registry,
    read_work_task_spec,
    update_work_task_entry,
    write_execution_state,
    write_work_task_registry,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    append_project_log,
    read_project_state,
    write_project_state,
)

DirectorRunnerCallable = Callable[[str], DirectorResult]


@dataclass(frozen=True)
class WorkflowTaskRuntime:
    """Loaded runtime state for one active workflow work task."""

    project: ProjectState
    execution_state: ExecutionState
    work_task_entry: WorkTaskRegistryEntry
    work_task: WorkTaskSpec
    capability_registry: CapabilityRegistry


class WorkflowTaskRuntimeError(RuntimeError):
    """Raised when a workflow task cannot be executed safely."""


def load_active_workflow_task(
    project_id: str,
    work_task_id: str,
    capability_name: str,
    *,
    capability_registry: CapabilityRegistry | None = None,
) -> WorkflowTaskRuntime:
    """Load and validate one active workflow work task."""
    project = read_project_state(project_id)
    execution_state = read_execution_state(project)
    if execution_state is None:
        raise ProjectStorageError("Director execution state is missing.")
    registry = read_work_task_registry(project)
    entry = find_work_task_entry(registry, work_task_id)
    if entry is None:
        raise ProjectStorageError(f"Work task not found: {work_task_id}.")
    if execution_state.active_work_task_id != work_task_id:
        raise WorkflowTaskRuntimeError("Only the active work task can be executed.")
    if entry.status not in {RuntimeTaskStatus.READY, RuntimeTaskStatus.IN_PROGRESS}:
        raise WorkflowTaskRuntimeError(
            f"Work task {work_task_id} is not ready for execution."
        )
    work_task = read_work_task_spec(project, entry)
    registry_capabilities = capability_registry or load_capability_registry()
    capability = registry_capabilities.require(work_task.assigned_capability)
    if capability.type is not CapabilityType.WORKFLOW:
        raise WorkflowTaskRuntimeError(
            f"Capability {capability.name} is not a workflow."
        )
    if capability.name != capability_name:
        raise WorkflowTaskRuntimeError(
            f"Workflow {capability.name} cannot be executed by {capability_name}."
        )
    return WorkflowTaskRuntime(
        project=project,
        execution_state=execution_state,
        work_task_entry=entry,
        work_task=work_task,
        capability_registry=registry_capabilities,
    )


def mark_workflow_task_in_progress(
    runtime: WorkflowTaskRuntime,
) -> WorkflowTaskRuntime:
    """Persist the work task as in progress and clear its last error."""
    registry = read_work_task_registry(runtime.project)
    updated_entry = runtime.work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.IN_PROGRESS,
            "last_error": None,
            "updated_at": utc_now(),
        }
    )
    write_work_task_registry(
        runtime.project,
        update_work_task_entry(registry, updated_entry),
    )
    return WorkflowTaskRuntime(
        project=runtime.project,
        execution_state=runtime.execution_state,
        work_task_entry=updated_entry,
        work_task=runtime.work_task,
        capability_registry=runtime.capability_registry,
    )


def complete_workflow_task(
    runtime: WorkflowTaskRuntime,
    *,
    output_files: list[str],
    messages: list,
    model_selection: LlmModelSelection | None,
    director_runner: DirectorRunnerCallable | None = None,
    diary_entry: str,
) -> WorkTaskExecutionResult:
    """Mark a workflow task completed and run Director continuation."""
    now = utc_now()
    registry = read_work_task_registry(runtime.project)
    completed_entry = runtime.work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.COMPLETED,
            "output_files": output_files,
            "last_error": None,
            "updated_at": now,
        }
    )
    updated_state = runtime.execution_state.model_copy(
        update={
            "workflow_status": DirectorWorkflowStatus.IDLE,
            "task_statuses": {
                **runtime.execution_state.task_statuses,
                runtime.work_task.source_task_id: RuntimeTaskStatus.COMPLETED,
            },
            "active_work_task_id": None,
            "updated_at": now,
        }
    )
    write_work_task_registry(
        runtime.project,
        update_work_task_entry(registry, completed_entry),
    )
    write_execution_state(runtime.project, updated_state)
    append_project_diary(runtime.project, diary_entry)
    messages.append(messenger.success(f"{runtime.work_task.id} completed."))
    updated_project = _persist_project_messages(runtime.project, messages)
    director_result = _run_director_continuation(
        project_id=updated_project.project_id,
        model_selection=model_selection,
        capability_registry=runtime.capability_registry,
        director_runner=director_runner,
    )
    if not director_result.success:
        warning = messenger.warning(
            f"{runtime.work_task.id} completed, but Director continuation stopped: "
            + _director_failure_reason(director_result)
        )
        project_after_director = _persist_project_messages(
            director_result.project or updated_project,
            [warning],
        )
        return WorkTaskExecutionResult(
            success=False,
            status=director_result.status,
            project_id=updated_project.project_id,
            project=project_after_director,
            execution_state=director_result.execution_state or updated_state,
            work_task=completed_entry,
            messages=[*messages, *director_result.messages, warning],
            error_code=director_result.error_code,
        )
    return WorkTaskExecutionResult(
        success=True,
        status=DirectorWorkflowStatus.COMPLETED,
        project_id=updated_project.project_id,
        project=director_result.project or updated_project,
        execution_state=director_result.execution_state or updated_state,
        work_task=completed_entry,
        messages=[*messages, *director_result.messages],
    )


def fail_workflow_task(
    runtime: WorkflowTaskRuntime | None,
    *,
    text: str,
    error_code: DirectorErrorCode,
    operation: str,
    retryable: bool,
) -> WorkTaskExecutionResult:
    """Persist a workflow failure as retryable or terminal."""
    if runtime is None:
        return WorkTaskExecutionResult(
            success=False,
            status=DirectorWorkflowStatus.FAILED,
            messages=[messenger.error(text)],
            error_code=error_code,
        )

    now = utc_now()
    failed_entry = runtime.work_task_entry.model_copy(
        update={
            "status": (
                RuntimeTaskStatus.IN_PROGRESS if retryable else RuntimeTaskStatus.FAILED
            ),
            "last_error": text,
            "updated_at": now,
        }
    )
    failed_state = runtime.execution_state.model_copy(
        update={
            "workflow_status": (
                DirectorWorkflowStatus.WAITING_FOR_WORK
                if retryable
                else DirectorWorkflowStatus.FAILED
            ),
            "task_statuses": {
                **runtime.execution_state.task_statuses,
                runtime.work_task.source_task_id: (
                    RuntimeTaskStatus.IN_PROGRESS
                    if retryable
                    else RuntimeTaskStatus.FAILED
                ),
            },
            "active_work_task_id": runtime.work_task.id,
            "updated_at": now,
        }
    )
    try:
        registry = read_work_task_registry(runtime.project)
        write_work_task_registry(
            runtime.project,
            update_work_task_entry(registry, failed_entry),
        )
        write_execution_state(runtime.project, failed_state)
        append_project_log(
            runtime.project,
            "workflow-task.log",
            (
                f"{utc_now().isoformat()} "
                f"operation={operation} "
                f"status=failed "
                f"error_code={error_code.value} "
                f"message={text}\n"
            ),
        )
        project = _persist_project_messages(runtime.project, [messenger.error(text)])
    except ProjectStorageError:
        project = runtime.project
    return WorkTaskExecutionResult(
        success=False,
        status=failed_state.workflow_status,
        project_id=runtime.project.project_id,
        project=project,
        execution_state=failed_state,
        work_task=failed_entry,
        messages=[messenger.error(text)],
        error_code=error_code,
    )


def _run_director_continuation(
    *,
    project_id: str,
    model_selection: LlmModelSelection | None,
    capability_registry: CapabilityRegistry,
    director_runner: DirectorRunnerCallable | None,
) -> DirectorResult:
    if director_runner is not None:
        return director_runner(project_id)
    return start_director_cycle(
        project_id,
        model_selection=model_selection,
        capability_registry=capability_registry,
    )


def _persist_project_messages(project: ProjectState, messages: list) -> ProjectState:
    updated = project.model_copy(
        update={
            "messages": [*project.messages, *messages],
            "updated_at": utc_now(),
        }
    )
    write_project_state(updated)
    return updated


def _director_failure_reason(director_result: DirectorResult) -> str:
    if director_result.messages:
        return director_result.messages[-1].text
    if director_result.error_code is not None:
        return director_result.error_code.value
    return "Director could not prepare the next production task."
