"""Deterministic Director orchestration for one production scheduling cycle."""

import re
from collections.abc import Callable

from game_studio.domain.capabilities import (
    CapabilityDefinition,
    CapabilityRegistry,
    CapabilityType,
)
from game_studio.domain.director import (
    ContextArtifact,
    ContextSummary,
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    SelectedTaskContext,
    WorkTaskRegistry,
    WorkTaskRegistryEntry,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.production_plan import (
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionTask,
    ProductionTaskStatus,
)
from game_studio.domain.project import (
    BriefApprovalStatus,
    ProjectStage,
    ProjectState,
    utc_now,
)
from game_studio.services import messenger
from game_studio.services.capability_registry import (
    CapabilityRegistryError,
    load_capability_registry,
)
from game_studio.services.context_summarizer import (
    ContextSummarizerError,
    run_context_summarizer,
)
from game_studio.services.director_storage import (
    append_project_diary,
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
    write_work_task_document,
    write_work_task_registry,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    append_project_log,
    project_binary_exists,
    read_brief_markdown,
    read_production_plan_json,
    read_project_document,
    read_project_state,
    write_project_state,
)
from game_studio.services.task_writer import (
    TaskWriterError,
    render_work_task_json,
    run_task_writer,
)

ContextSummarizerCallable = Callable[
    [SelectedTaskContext, ProductionTask],
    ContextSummary,
]
TaskWriterCallable = Callable[
    [str, ProductionTask, ContextSummary, CapabilityDefinition],
    WorkTaskSpec,
]


def start_director_cycle(
    project_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    summarizer: ContextSummarizerCallable | None = None,
    task_writer: TaskWriterCallable | None = None,
) -> DirectorResult:
    """Prepare one work task from the approved production plan and stop."""
    project: ProjectState | None = None
    try:
        project = read_project_state(project_id)
        precondition = _validate_start_preconditions(project)
        if precondition is not None:
            return precondition

        registry = capability_registry or load_capability_registry()
        document = ProductionPlanDocument.model_validate_json(
            read_production_plan_json(project)
        )
        if document.approval_status is not ProductionPlanApprovalStatus.APPROVED:
            return _failure(
                "Approve the production plan before starting production.",
                DirectorErrorCode.PRECONDITION_FAILED,
                project=project,
                operation="start_director_cycle",
            )

        execution_state = read_execution_state(project)
        if execution_state is None:
            execution_state = initialize_execution_state(project, document)
        else:
            execution_state = _merge_execution_state(execution_state, document)

        work_registry = read_work_task_registry(project)
        if execution_state.paused:
            return _persist_project_messages(
                project,
                execution_state,
                None,
                [
                    messenger.warning(
                        "Director is paused. Resume production before scheduling work."
                    )
                ],
            )
        if execution_state.active_work_task_id is not None:
            active_entry = _find_work_task(
                work_registry,
                execution_state.active_work_task_id,
            )
            return _persist_project_messages(
                project,
                execution_state,
                active_entry,
                [
                    messenger.warning(
                        "A work task is already active. Complete it before starting "
                        "another Director cycle."
                    )
                ],
            )

        messages = [
            messenger.progress("Starting production scheduling..."),
            messenger.progress("Checking executable tasks..."),
        ]
        executable = find_executable_tasks(
            document=document,
            execution_state=execution_state,
            work_registry=work_registry,
            project=project,
            capability_registry=registry,
        )
        selected_task = select_next_task(executable)
        if selected_task is None:
            block_reason = describe_no_executable_task_reason(
                document=document,
                execution_state=execution_state,
                work_registry=work_registry,
                project=project,
                capability_registry=registry,
            )
            updated_state = execution_state.model_copy(
                update={
                    "workflow_status": DirectorWorkflowStatus.BLOCKED,
                    "updated_at": utc_now(),
                }
            )
            write_execution_state(project, updated_state)
            return _persist_project_messages(
                project,
                updated_state,
                None,
                [
                    *messages,
                    messenger.warning(
                        "No executable production task is ready. " + block_reason
                    ),
                ],
                status=DirectorWorkflowStatus.BLOCKED,
                error_code=DirectorErrorCode.NO_EXECUTABLE_TASK,
            )

        capability = resolve_execution_capability(selected_task, registry)
        if capability is None:
            return _failure(
                f"No execution capability is available for {selected_task.id}.",
                DirectorErrorCode.CAPABILITY_ERROR,
                project=project,
                execution_state=execution_state,
                operation="start_director_cycle",
            )

        work_task_id = _next_work_task_id(work_registry)
        messages.extend(
            [
                messenger.progress(f"Preparing {selected_task.name} task..."),
                messenger.progress("Summarizing context..."),
            ]
        )
        selected_context = collect_selected_context(project, selected_task, capability)
        summary = (
            summarizer(selected_context, selected_task)
            if summarizer
            else run_context_summarizer(
                selected_context=selected_context,
                production_task=selected_task,
                model_selection=model_selection,
            )
        )
        messages.append(messenger.progress("Writing work task..."))
        spec = _write_task_spec(
            work_task_id=work_task_id,
            selected_task=selected_task,
            summary=summary,
            capability=capability,
            task_writer=task_writer,
            model_selection=model_selection,
        )
        task_file = _work_task_file(work_task_id, selected_task.name)
        entry = WorkTaskRegistryEntry(
            id=work_task_id,
            source_task_id=selected_task.id,
            assigned_capability=capability.name,
            status=RuntimeTaskStatus.READY,
            task_file=task_file,
        )
        now = utc_now()
        updated_registry = work_registry.model_copy(
            update={"tasks": [*work_registry.tasks, entry]}
        )
        updated_state = execution_state.model_copy(
            update={
                "workflow_status": DirectorWorkflowStatus.WAITING_FOR_WORK,
                "task_statuses": {
                    **execution_state.task_statuses,
                    selected_task.id: RuntimeTaskStatus.IN_PROGRESS,
                },
                "selected_task_id": selected_task.id,
                "active_work_task_id": entry.id,
                "updated_at": now,
            }
        )
        success_message = messenger.success(f"Work task {entry.id} is ready.")

        write_work_task_document(
            project,
            entry.task_file,
            render_work_task_json(spec),
        )
        write_work_task_registry(project, updated_registry)
        write_execution_state(project, updated_state)
        append_project_diary(
            project,
            f"- Prepared {entry.id} for {capability.name}.",
        )
        updated_project = project.model_copy(
            update={
                "messages": [*project.messages, *messages, success_message],
                "updated_at": now,
            }
        )
        write_project_state(updated_project)
        return DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            project_id=project.project_id,
            project=updated_project,
            execution_state=updated_state,
            work_task=entry,
            work_task_spec=spec,
            messages=[*messages, success_message],
        )
    except ProjectStorageError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            project=project,
            operation="start_director_cycle",
        )
    except CapabilityRegistryError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CAPABILITY_ERROR,
            project=project,
            operation="start_director_cycle",
        )
    except ContextSummarizerError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.SUMMARIZER_ERROR,
            project=project,
            operation="start_director_cycle",
        )
    except TaskWriterError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.TASK_WRITER_ERROR,
            project=project,
            operation="start_director_cycle",
        )
    except ValueError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CONTEXT_ERROR,
            project=project,
            operation="start_director_cycle",
        )
    except Exception as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.INTERNAL_ERROR,
            project=project,
            operation="start_director_cycle",
        )


def initialize_execution_state(
    project: ProjectState,
    document: ProductionPlanDocument,
) -> ExecutionState:
    """Create runtime task statuses from the immutable approved plan."""
    return ExecutionState(
        project_id=project.project_id,
        production_plan_version=document.version,
        workflow_status=DirectorWorkflowStatus.IDLE,
        task_statuses={
            task.id: _runtime_status_from_plan_status(task.status)
            for task in document.plan.tasks
        },
    )


def find_executable_tasks(
    *,
    document: ProductionPlanDocument,
    execution_state: ExecutionState,
    work_registry: WorkTaskRegistry,
    project: ProjectState,
    capability_registry: CapabilityRegistry,
) -> list[ProductionTask]:
    """Return all currently executable production tasks in plan order."""
    if execution_state.paused:
        return []
    executable: list[ProductionTask] = []
    for task in document.plan.tasks:
        if is_task_executable(
            task=task,
            document=document,
            execution_state=execution_state,
            work_registry=work_registry,
            project=project,
            capability_registry=capability_registry,
        ):
            executable.append(task)
    return executable


def is_task_executable(
    *,
    task: ProductionTask,
    document: ProductionPlanDocument,
    execution_state: ExecutionState,
    work_registry: WorkTaskRegistry,
    project: ProjectState,
    capability_registry: CapabilityRegistry,
) -> bool:
    """Return whether one production task can be prepared now."""
    status = execution_state.task_statuses.get(task.id, RuntimeTaskStatus.PENDING)
    if status in {RuntimeTaskStatus.COMPLETED, RuntimeTaskStatus.IN_PROGRESS}:
        return False
    if any(entry.source_task_id == task.id for entry in work_registry.tasks):
        return False
    for dependency_id in task.blocked_by:
        if (
            execution_state.task_statuses.get(dependency_id)
            is not RuntimeTaskStatus.COMPLETED
        ):
            return False
    if resolve_execution_capability(task, capability_registry) is None:
        return False
    return all(
        required_input_exists(
            project=project,
            document=document,
            execution_state=execution_state,
            artifact_name=artifact_name,
        )
        for artifact_name in task.required_inputs
    )


def select_next_task(tasks: list[ProductionTask]) -> ProductionTask | None:
    """Select exactly one task using deterministic ordering."""
    if not tasks:
        return None
    return tasks[0]


def describe_no_executable_task_reason(
    *,
    document: ProductionPlanDocument,
    execution_state: ExecutionState,
    work_registry: WorkTaskRegistry,
    project: ProjectState,
    capability_registry: CapabilityRegistry,
) -> str:
    """Explain why the Director cannot schedule another task right now."""
    if execution_state.paused:
        return "Director is paused."
    if execution_state.active_work_task_id is not None:
        return f"Active work task {execution_state.active_work_task_id} is still open."

    reasons = [
        _task_not_ready_reason(
            task=task,
            document=document,
            execution_state=execution_state,
            work_registry=work_registry,
            project=project,
            capability_registry=capability_registry,
        )
        for task in document.plan.tasks
    ]
    incomplete_reasons = [reason for reason in reasons if reason]
    if not incomplete_reasons:
        return "All production tasks are completed; the production queue has ended."
    return " ".join(incomplete_reasons)[:900]


def resolve_execution_capability(
    task: ProductionTask,
    registry: CapabilityRegistry,
) -> CapabilityDefinition | None:
    """Resolve the first agent or workflow capability for a task."""
    for capability_name in task.recommended_capabilities:
        try:
            capability = registry.require(capability_name)
        except ValueError:
            continue
        if capability.type in {CapabilityType.AGENT, CapabilityType.WORKFLOW}:
            return capability
    return None


def _task_not_ready_reason(
    *,
    task: ProductionTask,
    document: ProductionPlanDocument,
    execution_state: ExecutionState,
    work_registry: WorkTaskRegistry,
    project: ProjectState,
    capability_registry: CapabilityRegistry,
) -> str | None:
    status = execution_state.task_statuses.get(task.id, RuntimeTaskStatus.PENDING)
    if status is RuntimeTaskStatus.COMPLETED:
        return None

    prepared = _prepared_work_task_for_source(work_registry, task.id)
    if prepared is not None:
        return (
            f"{task.id} has prepared work task {prepared.id} "
            f"in state {prepared.status.value}."
        )

    incomplete_dependencies = [
        dependency_id
        for dependency_id in task.blocked_by
        if execution_state.task_statuses.get(dependency_id)
        is not RuntimeTaskStatus.COMPLETED
    ]
    if incomplete_dependencies:
        return (
            f"{task.id} waits for dependencies: {', '.join(incomplete_dependencies)}."
        )

    if resolve_execution_capability(task, capability_registry) is None:
        return f"{task.id} has no available executable capability."

    missing_inputs = [
        artifact_name
        for artifact_name in task.required_inputs
        if not required_input_exists(
            project=project,
            document=document,
            execution_state=execution_state,
            artifact_name=artifact_name,
        )
    ]
    if missing_inputs:
        return f"{task.id} waits for artifacts: {', '.join(missing_inputs)}."

    if status is RuntimeTaskStatus.FAILED:
        return f"{task.id} is failed and needs human recovery."
    if status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW:
        return f"{task.id} is waiting for human review."
    return f"{task.id} is {status.value} but could not be scheduled."


def _prepared_work_task_for_source(
    registry: WorkTaskRegistry,
    source_task_id: str,
) -> WorkTaskRegistryEntry | None:
    for entry in registry.tasks:
        if entry.source_task_id == source_task_id:
            return entry
    return None


def required_input_exists(
    *,
    project: ProjectState,
    document: ProductionPlanDocument,
    execution_state: ExecutionState,
    artifact_name: str,
) -> bool:
    """Return whether a required artifact exists for runtime scheduling."""
    try:
        path = _artifact_project_path(project, artifact_name)
    except ValueError:
        return False
    if path is not None:
        try:
            read_project_document(project, path)
        except ProjectStorageError:
            return False
        return True

    producer = _producer_for_artifact(document, artifact_name)
    if producer is None:
        return False
    if (
        execution_state.task_statuses.get(producer.id)
        is not RuntimeTaskStatus.COMPLETED
    ):
        return False
    generated_path = _generated_artifact_path(artifact_name)
    if _is_binary_artifact(artifact_name):
        try:
            return project_binary_exists(project, generated_path)
        except ProjectStorageError:
            return False
    try:
        read_project_document(project, generated_path)
    except ProjectStorageError:
        return False
    return True


def collect_selected_context(
    project: ProjectState,
    task: ProductionTask,
    capability: CapabilityDefinition,
) -> SelectedTaskContext:
    """Collect the bounded context for one selected production task."""
    brief_markdown = read_brief_markdown(project)
    artifacts = []
    seen = set()
    for artifact_name in task.required_inputs:
        artifact_path = _artifact_project_path(project, artifact_name)
        if artifact_path is None:
            artifact_path = _generated_artifact_path(artifact_name)
        if artifact_path in seen:
            continue
        content = (
            f"{artifact_name} exists at {artifact_path}."
            if _is_binary_artifact(artifact_name)
            else read_project_document(project, artifact_path)
        )
        artifacts.append(
            ContextArtifact(
                name=artifact_name,
                path=artifact_path,
                content=content,
            )
        )
        seen.add(artifact_path)
    return SelectedTaskContext(
        production_task_id=task.id,
        production_task_name=task.name,
        assigned_capability=capability.name,
        capability_description=capability.description,
        project_brief_markdown=brief_markdown,
        artifacts=artifacts,
    )


def _write_task_spec(
    *,
    work_task_id: str,
    selected_task: ProductionTask,
    summary: ContextSummary,
    capability: CapabilityDefinition,
    task_writer: TaskWriterCallable | None,
    model_selection: LlmModelSelection | None,
) -> WorkTaskSpec:
    try:
        return (
            task_writer(work_task_id, selected_task, summary, capability)
            if task_writer
            else run_task_writer(
                work_task_id=work_task_id,
                production_task=selected_task,
                context_summary=summary,
                capability=capability,
                model_selection=model_selection,
            )
        )
    except TaskWriterError:
        raise
    except Exception as error:
        raise TaskWriterError(_safe_error_text(error)) from error


def _validate_start_preconditions(project: ProjectState) -> DirectorResult | None:
    if project.project_brief.approval_status is not BriefApprovalStatus.APPROVED:
        return _failure(
            "Approve the Project Brief before starting production.",
            DirectorErrorCode.PRECONDITION_FAILED,
            project=project,
            operation="start_director_cycle",
        )
    if (
        project.current_stage is not ProjectStage.PRODUCTION_PLAN_APPROVED
        or project.production_plan is None
    ):
        return _failure(
            "Approve the production plan before starting production.",
            DirectorErrorCode.PRECONDITION_FAILED,
            project=project,
            operation="start_director_cycle",
        )
    return None


def _merge_execution_state(
    execution_state: ExecutionState,
    document: ProductionPlanDocument,
) -> ExecutionState:
    statuses = dict(execution_state.task_statuses)
    for task in document.plan.tasks:
        statuses.setdefault(task.id, _runtime_status_from_plan_status(task.status))
    return execution_state.model_copy(
        update={
            "production_plan_version": document.version,
            "task_statuses": statuses,
        }
    )


def _runtime_status_from_plan_status(status: ProductionTaskStatus) -> RuntimeTaskStatus:
    if status is ProductionTaskStatus.READY:
        return RuntimeTaskStatus.READY
    if status is ProductionTaskStatus.IN_PROGRESS:
        return RuntimeTaskStatus.IN_PROGRESS
    if status is ProductionTaskStatus.COMPLETED:
        return RuntimeTaskStatus.COMPLETED
    if status is ProductionTaskStatus.FAILED:
        return RuntimeTaskStatus.FAILED
    return RuntimeTaskStatus.PENDING


def _artifact_project_path(project: ProjectState, artifact_name: str) -> str | None:
    if artifact_name == "project-brief.md":
        return project.project_brief.path
    if artifact_name == "production-plan.json":
        return project.document_paths.production_plan
    _validate_artifact_name(artifact_name)
    return None


def _generated_artifact_path(artifact_name: str) -> str:
    _validate_artifact_name(artifact_name)
    return f"studio/{artifact_name}"


def _validate_artifact_name(artifact_name: str) -> None:
    if artifact_name in {"", ".", ".."}:
        raise ValueError("Artifact name is invalid.")
    if "/" in artifact_name or "\\" in artifact_name:
        raise ValueError("Artifact name must not contain path separators.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", artifact_name):
        raise ValueError("Artifact name contains unsupported characters.")


def _is_binary_artifact(artifact_name: str) -> bool:
    return artifact_name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))


def _producer_for_artifact(
    document: ProductionPlanDocument,
    artifact_name: str,
) -> ProductionTask | None:
    for task in document.plan.tasks:
        if artifact_name in task.outputs:
            return task
    return None


def _next_work_task_id(registry: WorkTaskRegistry) -> str:
    highest = 0
    for entry in registry.tasks:
        match = re.fullmatch(r"WT-([0-9]{3})", entry.id)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"WT-{highest + 1:03d}"


def _work_task_file(work_task_id: str, task_name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", task_name.strip()).strip("-").lower()
    if not slug:
        slug = "work-task"
    return f"studio/work-tasks/{work_task_id}-{slug}.json"


def _find_work_task(
    registry: WorkTaskRegistry,
    work_task_id: str,
) -> WorkTaskRegistryEntry | None:
    for entry in registry.tasks:
        if entry.id == work_task_id:
            return entry
    return None


def _persist_project_messages(
    project: ProjectState,
    execution_state: ExecutionState,
    work_task: WorkTaskRegistryEntry | None,
    messages,
    *,
    status: DirectorWorkflowStatus | None = None,
    error_code: DirectorErrorCode | None = None,
) -> DirectorResult:
    now = utc_now()
    updated_project = project.model_copy(
        update={
            "messages": [*project.messages, *messages],
            "updated_at": now,
        }
    )
    write_project_state(updated_project)
    return DirectorResult(
        success=error_code is None,
        status=status or execution_state.workflow_status,
        project_id=project.project_id,
        project=updated_project,
        execution_state=execution_state,
        work_task=work_task,
        messages=list(messages),
        error_code=error_code,
    )


def _failure(
    text: str,
    error_code: DirectorErrorCode,
    *,
    project: ProjectState | None = None,
    execution_state: ExecutionState | None = None,
    operation: str,
) -> DirectorResult:
    if project is not None:
        _append_failure_log(project, operation, error_code, text)
    return DirectorResult(
        success=False,
        status=DirectorWorkflowStatus.FAILED,
        project_id=project.project_id if project else None,
        project=project,
        execution_state=execution_state,
        messages=[messenger.error(text)],
        error_code=error_code,
    )


def _append_failure_log(
    project: ProjectState,
    operation: str,
    error_code: DirectorErrorCode,
    text: str,
) -> None:
    try:
        append_project_log(
            project,
            "director.log",
            (
                f"{utc_now().isoformat()} "
                f"operation={operation} "
                f"status=failed "
                f"error_code={error_code.value} "
                f"message={text}\n"
            ),
        )
    except ProjectStorageError:
        return


def _safe_error_text(error: Exception) -> str:
    text = str(error) or error.__class__.__name__
    return text[:1000]
