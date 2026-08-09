"""Persistence helpers for Director runtime artifacts."""

from pydantic import ValidationError

from game_studio.domain.director import (
    ExecutionState,
    WorkTaskRegistry,
    WorkTaskRegistryEntry,
    WorkTaskSpec,
)
from game_studio.domain.project import ProjectState
from game_studio.services.project_storage import (
    ProjectStorageError,
    project_document_exists,
    read_project_document,
    write_project_document,
)

EXECUTION_STATE_PATH = "studio/execution-state.json"
WORK_TASK_REGISTRY_PATH = "studio/work-tasks.json"
PROJECT_DIARY_PATH = "studio/implementation-diary.md"


def read_execution_state(project: ProjectState) -> ExecutionState | None:
    """Read Director runtime execution state, if it exists."""
    if not project_document_exists(project, EXECUTION_STATE_PATH):
        return None
    try:
        content = read_project_document(project, EXECUTION_STATE_PATH)
    except ProjectStorageError as error:
        raise ProjectStorageError("Could not read execution state.") from error
    try:
        return ExecutionState.model_validate_json(content)
    except (ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read execution state.") from error


def write_execution_state(project: ProjectState, state: ExecutionState) -> None:
    """Persist Director runtime execution state."""
    write_project_document(
        project,
        EXECUTION_STATE_PATH,
        state.model_dump_json(indent=2),
    )


def read_work_task_registry(project: ProjectState) -> WorkTaskRegistry:
    """Read the work-task registry, treating a missing registry as empty."""
    try:
        content = read_project_document(project, WORK_TASK_REGISTRY_PATH)
    except ProjectStorageError:
        return WorkTaskRegistry()
    try:
        return WorkTaskRegistry.model_validate_json(content)
    except (ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read work-task registry.") from error


def write_work_task_registry(
    project: ProjectState,
    registry: WorkTaskRegistry,
) -> None:
    """Persist the work-task registry."""
    write_project_document(
        project,
        WORK_TASK_REGISTRY_PATH,
        registry.model_dump_json(indent=2),
    )


def write_work_task_document(
    project: ProjectState,
    task_file: str,
    content: str,
) -> None:
    """Persist one detailed work-task document."""
    write_project_document(project, task_file, content)


def find_work_task_entry(
    registry: WorkTaskRegistry,
    work_task_id: str,
) -> WorkTaskRegistryEntry | None:
    """Find one work-task registry entry by ID."""
    for entry in registry.tasks:
        if entry.id == work_task_id:
            return entry
    return None


def read_work_task_spec(
    project: ProjectState,
    entry: WorkTaskRegistryEntry,
) -> WorkTaskSpec:
    """Read the immutable work-task JSON specification."""
    try:
        content = read_project_document(project, entry.task_file)
        return WorkTaskSpec.model_validate_json(content)
    except (ProjectStorageError, ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read work-task document.") from error


def update_work_task_entry(
    registry: WorkTaskRegistry,
    updated_entry: WorkTaskRegistryEntry,
) -> WorkTaskRegistry:
    """Return a registry with one updated work-task entry."""
    replaced = False
    entries: list[WorkTaskRegistryEntry] = []
    for entry in registry.tasks:
        if entry.id == updated_entry.id:
            entries.append(updated_entry)
            replaced = True
        else:
            entries.append(entry)
    if not replaced:
        raise ProjectStorageError(f"Work task not found: {updated_entry.id}.")
    return registry.model_copy(update={"tasks": entries})


def append_project_diary(project: ProjectState, entry: str) -> None:
    """Append a human-readable project diary entry under studio/."""
    existing = ""
    try:
        existing = read_project_document(project, PROJECT_DIARY_PATH)
    except ProjectStorageError:
        existing = ""
    separator = "" if not existing or existing.endswith("\n") else "\n"
    write_project_document(
        project,
        PROJECT_DIARY_PATH,
        f"{existing}{separator}{entry}\n",
    )
