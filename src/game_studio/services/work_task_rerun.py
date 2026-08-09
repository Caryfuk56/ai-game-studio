"""Debug support for rerunning completed stored work tasks."""

from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorWorkflowStatus,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
)
from game_studio.domain.project import ProjectState, utc_now
from game_studio.services import messenger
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


class WorkTaskRerunError(RuntimeError):
    """Raised when a stored work task cannot be prepared for rerun."""


def prepare_work_task_rerun(
    project_id: str,
    work_task_id: str,
) -> WorkTaskExecutionResult:
    """Make a completed stored work task active again for explicit debugging."""
    project: ProjectState | None = None
    try:
        project = read_project_state(project_id)
        execution_state = read_execution_state(project)
        if execution_state is None:
            raise WorkTaskRerunError("Director execution state is missing.")
        if execution_state.paused:
            raise WorkTaskRerunError(
                "Director is paused. Resume production before rerunning a task."
            )

        registry = read_work_task_registry(project)
        entry = find_work_task_entry(registry, work_task_id)
        if entry is None:
            raise WorkTaskRerunError(f"Work task not found: {work_task_id}.")
        active_entry = (
            find_work_task_entry(registry, execution_state.active_work_task_id)
            if execution_state.active_work_task_id is not None
            else None
        )
        if (
            active_entry is not None
            and active_entry.id != entry.id
            and active_entry.status is RuntimeTaskStatus.IN_PROGRESS
        ):
            raise WorkTaskRerunError(
                "A different work task is currently running. Complete it before "
                "rerunning this task."
            )
        if entry.status is not RuntimeTaskStatus.COMPLETED:
            raise WorkTaskRerunError("Only completed work tasks can be rerun.")

        work_task = read_work_task_spec(project, entry)
        now = utc_now()
        rerun_entry = entry.model_copy(
            update={
                "status": RuntimeTaskStatus.READY,
                "review_attempts": 0,
                "output_files": [],
                "last_review": None,
                "last_error": None,
                "updated_at": now,
            }
        )
        task_statuses = {
            **execution_state.task_statuses,
            work_task.source_task_id: RuntimeTaskStatus.IN_PROGRESS,
        }
        if active_entry is not None and active_entry.id != entry.id:
            task_statuses[active_entry.source_task_id] = RuntimeTaskStatus.READY
        updated_state = execution_state.model_copy(
            update={
                "workflow_status": DirectorWorkflowStatus.WAITING_FOR_WORK,
                "selected_task_id": work_task.source_task_id,
                "active_work_task_id": rerun_entry.id,
                "task_statuses": task_statuses,
                "updated_at": now,
            }
        )
        write_work_task_registry(
            project,
            update_work_task_entry(registry, rerun_entry),
        )
        write_execution_state(project, updated_state)
        append_project_diary(
            project,
            f"- Debug rerun requested for {work_task.id}.",
        )
        message = messenger.warning(
            f"Debug rerun prepared for {work_task.id}. Previous outputs may be "
            "overwritten."
        )
        updated_project = _persist_project_messages(project, [message])
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            project_id=updated_project.project_id,
            project=updated_project,
            execution_state=updated_state,
            work_task=rerun_entry,
            messages=[message],
        )
    except (ProjectStorageError, WorkTaskRerunError) as error:
        text = str(error) or error.__class__.__name__
        if project is not None:
            _append_failure_log(project, work_task_id, text)
        return WorkTaskExecutionResult(
            success=False,
            status=DirectorWorkflowStatus.FAILED,
            project_id=project.project_id if project else project_id,
            project=project,
            messages=[messenger.error(text)],
            error_code=DirectorErrorCode.PRECONDITION_FAILED,
        )


def _persist_project_messages(
    project: ProjectState,
    messages: list,
) -> ProjectState:
    updated = project.model_copy(
        update={
            "messages": [*project.messages, *messages],
            "updated_at": utc_now(),
        }
    )
    write_project_state(updated)
    return updated


def _append_failure_log(
    project: ProjectState,
    work_task_id: str,
    text: str,
) -> None:
    try:
        append_project_log(
            project,
            "work-task-rerun.log",
            (
                f"{utc_now().isoformat()} "
                "operation=prepare_work_task_rerun "
                "status=failed "
                f"work_task_id={work_task_id} "
                f"message={text}\n"
            ),
        )
    except ProjectStorageError:
        return
