"""Application service for executing prepared work tasks."""

from collections.abc import Callable

from game_studio.config.llm import resolve_model_name
from game_studio.config.project import MAX_WORK_TASK_REVIEW_ATTEMPTS
from game_studio.domain.capabilities import (
    CapabilityDefinition,
    CapabilityRegistry,
    CapabilityType,
)
from game_studio.domain.director import (
    CapabilityExecutionArtifactResult,
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
    WorkTaskRegistry,
    WorkTaskRegistryEntry,
    WorkTaskReviewResult,
    WorkTaskReviewVerdict,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.project import ProjectState, utc_now
from game_studio.services import messenger
from game_studio.services.capability_execution import (
    CapabilityExecutionError,
    run_capability_agent,
)
from game_studio.services.capability_registry import (
    CapabilityRegistryError,
    load_capability_registry,
)
from game_studio.services.context_summarizer import ContextSummarizerError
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
from game_studio.services.prompts import load_capability_prompt
from game_studio.services.work_task_outputs import (
    WorkTaskOutputError,
    persist_expected_output,
    validate_expected_outputs,
)
from game_studio.services.work_task_prompt_builder import (
    ContextSummarizerCallable,
    PreparedExecutionContext,
    WorkTaskPromptBuilderError,
    build_capability_prompt,
    prepare_execution_context,
)
from game_studio.services.work_task_reviewer import (
    WorkTaskReviewerError,
    run_work_task_reviewer,
)

DirectorRunnerCallable = Callable[[str], DirectorResult]
AgentRunnerCallable = Callable[
    [str, CapabilityDefinition, WorkTaskSpec],
    CapabilityExecutionArtifactResult,
]
ReviewerCallable = Callable[
    [WorkTaskSpec, CapabilityDefinition, PreparedExecutionContext, str],
    WorkTaskReviewResult,
]


def execute_work_task(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    agent_runner: AgentRunnerCallable | None = None,
    reviewer: ReviewerCallable | None = None,
    summarizer: ContextSummarizerCallable | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Execute one prepared work task through review and bounded revisions."""
    project: ProjectState | None = None
    execution_state: ExecutionState | None = None
    work_task_entry: WorkTaskRegistryEntry | None = None
    messages = []
    try:
        project = read_project_state(project_id)
        execution_state = _require_execution_state(project)
        registry = read_work_task_registry(project)
        work_task_entry = _require_work_task(registry, work_task_id)
        if execution_state.active_work_task_id != work_task_id:
            raise WorkTaskExecutionError("Only the active work task can be executed.")
        if work_task_entry.status not in {
            RuntimeTaskStatus.READY,
            RuntimeTaskStatus.IN_PROGRESS,
        }:
            raise WorkTaskExecutionError(
                f"Work task {work_task_id} is not ready for execution."
            )

        work_task = read_work_task_spec(project, work_task_entry)
        registry_capabilities = capability_registry or load_capability_registry()
        capability = _resolve_supported_capability(
            work_task.assigned_capability,
            registry_capabilities,
        )
        validate_expected_outputs(work_task)
        capability_instructions = load_capability_prompt(capability.relative_path or "")
        capability_profile = capability.model_profile or ModelProfile.STANDARD
        capability_model = resolve_model_name(capability_profile, model_selection)
        reviewer_model = resolve_model_name(ModelProfile.REASONING, model_selection)

        now = utc_now()
        work_task_entry = work_task_entry.model_copy(
            update={
                "status": RuntimeTaskStatus.IN_PROGRESS,
                "last_error": None,
                "updated_at": now,
            }
        )
        registry = update_work_task_entry(registry, work_task_entry)
        write_work_task_registry(project, registry)
        append_project_diary(
            project,
            f"- Started {work_task.id} using {capability.name}.",
        )

        messages.append(
            messenger.progress(
                f"Selected {work_task.id}: {work_task.title}. "
                f"Assigned agent: {capability.name}; model: {capability_model} "
                f"({capability_profile.value}). Token usage and cost are not "
                "available from the current structured provider response."
            )
        )
        prepared_context = prepare_execution_context(
            project=project,
            work_task=work_task,
            capability=capability,
            summarizer=summarizer,
        )
        for text in prepared_context.messages:
            messages.append(messenger.progress(text))

        previous_result: str | None = None
        review_result: WorkTaskReviewResult | None = None
        output_files: list[str] = []
        for attempt in range(1, MAX_WORK_TASK_REVIEW_ATTEMPTS + 1):
            messages.append(
                messenger.progress(
                    (
                        f"Starting {capability.name} for {work_task.id} "
                        f"with {capability_model}..."
                    )
                    if attempt == 1
                    else (
                        f"Revising {work_task.id} - review attempt "
                        f"{attempt} of {MAX_WORK_TASK_REVIEW_ATTEMPTS} "
                        f"with {capability_model}..."
                    )
                )
            )
            prompt = build_capability_prompt(
                capability_instructions=capability_instructions,
                work_task=work_task,
                prepared_context=prepared_context,
                previous_result=previous_result,
                review_result=review_result,
            )
            artifact = _run_agent(
                prompt=prompt,
                capability=capability,
                work_task=work_task,
                agent_runner=agent_runner,
                model_selection=model_selection,
            )
            output_files = persist_expected_output(
                project,
                work_task,
                artifact.artifact_markdown,
            )
            messages.append(messenger.success(f"Created {', '.join(output_files)}."))
            messages.append(
                messenger.progress(
                    f"Reviewing {work_task.id} with work_task_reviewer "
                    f"using {reviewer_model} ({ModelProfile.REASONING.value})."
                )
            )
            review_result = _run_reviewer(
                work_task=work_task,
                capability=capability,
                prepared_context=prepared_context,
                generated_artifact=artifact.artifact_markdown,
                reviewer=reviewer,
                model_selection=model_selection,
            )
            work_task_entry = work_task_entry.model_copy(
                update={
                    "review_attempts": attempt,
                    "output_files": output_files,
                    "last_review": review_result,
                    "updated_at": utc_now(),
                }
            )
            registry = update_work_task_entry(registry, work_task_entry)
            write_work_task_registry(project, registry)
            if review_result.verdict is WorkTaskReviewVerdict.APPROVED:
                messages.append(messenger.success(f"Review approved {work_task.id}."))
                return _complete_work_task(
                    project=project,
                    execution_state=execution_state,
                    registry=registry,
                    work_task_entry=work_task_entry,
                    work_task=work_task,
                    output_files=output_files,
                    messages=messages,
                    model_selection=model_selection,
                    capability_registry=registry_capabilities,
                    director_runner=director_runner,
                )

            messages.append(
                messenger.warning(f"Review requested changes for {work_task.id}.")
            )
            previous_result = artifact.artifact_markdown

        return _mark_human_review_required(
            project=project,
            execution_state=execution_state,
            registry=registry,
            work_task_entry=work_task_entry,
            work_task=work_task,
            output_files=output_files,
            review_result=review_result,
            messages=messages,
        )
    except ProjectStorageError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=False,
        )
    except CapabilityRegistryError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CAPABILITY_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=False,
        )
    except (
        WorkTaskExecutionError,
        WorkTaskOutputError,
        ValueError,
        FileNotFoundError,
    ) as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CAPABILITY_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=False,
        )
    except (WorkTaskPromptBuilderError, ContextSummarizerError) as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CONTEXT_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=True,
        )
    except CapabilityExecutionError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.EXECUTION_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=True,
        )
    except WorkTaskReviewerError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.REVIEW_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="execute_work_task",
            retryable=True,
        )


class WorkTaskExecutionError(RuntimeError):
    """Raised when work-task execution cannot start safely."""


def _require_execution_state(project: ProjectState) -> ExecutionState:
    state = read_execution_state(project)
    if state is None:
        raise ProjectStorageError("Director execution state is missing.")
    return state


def _require_work_task(
    registry: WorkTaskRegistry,
    work_task_id: str,
) -> WorkTaskRegistryEntry:
    entry = find_work_task_entry(registry, work_task_id)
    if entry is None:
        raise ProjectStorageError(f"Work task not found: {work_task_id}.")
    return entry


def _resolve_supported_capability(
    capability_name: str,
    registry: CapabilityRegistry,
) -> CapabilityDefinition:
    capability = registry.require(capability_name)
    if capability.type is not CapabilityType.AGENT:
        raise WorkTaskExecutionError(
            f"Capability {capability.name} is not an analytical agent."
        )
    if capability.relative_path is None:
        raise WorkTaskExecutionError(
            f"Capability {capability.name} does not define instructions."
        )
    return capability


def _run_agent(
    *,
    prompt: str,
    capability: CapabilityDefinition,
    work_task: WorkTaskSpec,
    agent_runner: AgentRunnerCallable | None,
    model_selection: LlmModelSelection | None,
) -> CapabilityExecutionArtifactResult:
    return (
        agent_runner(prompt, capability, work_task)
        if agent_runner
        else run_capability_agent(
            prompt=prompt,
            capability=capability,
            model_selection=model_selection,
        )
    )


def _run_reviewer(
    *,
    work_task: WorkTaskSpec,
    capability: CapabilityDefinition,
    prepared_context: PreparedExecutionContext,
    generated_artifact: str,
    reviewer: ReviewerCallable | None,
    model_selection: LlmModelSelection | None,
) -> WorkTaskReviewResult:
    return (
        reviewer(work_task, capability, prepared_context, generated_artifact)
        if reviewer
        else run_work_task_reviewer(
            work_task=work_task,
            capability=capability,
            prepared_context=prepared_context,
            generated_artifact=generated_artifact,
            model_selection=model_selection,
        )
    )


def _complete_work_task(
    *,
    project: ProjectState,
    execution_state: ExecutionState,
    registry: WorkTaskRegistry,
    work_task_entry: WorkTaskRegistryEntry,
    work_task: WorkTaskSpec,
    output_files: list[str],
    messages: list,
    model_selection: LlmModelSelection | None,
    capability_registry: CapabilityRegistry,
    director_runner: DirectorRunnerCallable | None,
) -> WorkTaskExecutionResult:
    now = utc_now()
    completed_entry = work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.COMPLETED,
            "output_files": output_files,
            "last_error": None,
            "updated_at": now,
        }
    )
    updated_registry = update_work_task_entry(registry, completed_entry)
    updated_state = execution_state.model_copy(
        update={
            "workflow_status": DirectorWorkflowStatus.IDLE,
            "task_statuses": {
                **execution_state.task_statuses,
                work_task.source_task_id: RuntimeTaskStatus.COMPLETED,
            },
            "active_work_task_id": None,
            "updated_at": now,
        }
    )
    write_work_task_registry(project, updated_registry)
    write_execution_state(project, updated_state)
    append_project_diary(
        project,
        (
            f"- {work_task.id} passed review and completed. "
            f"Output: {', '.join(output_files)}."
        ),
    )
    messages.append(messenger.success(f"{work_task.id} completed."))
    messages.append(messenger.progress("Director checking next tasks..."))
    updated_project = _persist_project_messages(project, messages)
    director_result = _run_director_continuation(
        project_id=updated_project.project_id,
        model_selection=model_selection,
        capability_registry=capability_registry,
        director_runner=director_runner,
    )
    if not director_result.success:
        warning = messenger.warning(
            f"{work_task.id} completed, but Director continuation stopped: "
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


def _mark_human_review_required(
    *,
    project: ProjectState,
    execution_state: ExecutionState,
    registry: WorkTaskRegistry,
    work_task_entry: WorkTaskRegistryEntry,
    work_task: WorkTaskSpec,
    output_files: list[str],
    review_result: WorkTaskReviewResult | None,
    messages: list,
) -> WorkTaskExecutionResult:
    now = utc_now()
    human_review_entry = work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            "output_files": output_files,
            "last_review": review_result,
            "updated_at": now,
        }
    )
    updated_registry = update_work_task_entry(registry, human_review_entry)
    updated_state = execution_state.model_copy(
        update={
            "workflow_status": DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
            "task_statuses": {
                **execution_state.task_statuses,
                work_task.source_task_id: RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            },
            "updated_at": now,
        }
    )
    write_work_task_registry(project, updated_registry)
    write_execution_state(project, updated_state)
    append_project_diary(
        project,
        (
            f"- {work_task.id} requires human review after three unsuccessful "
            "review attempts."
        ),
    )
    messages.append(
        messenger.warning(
            f"{work_task.id} could not be approved after 3 review attempts. "
            "Human review is required."
        )
    )
    updated_project = _persist_project_messages(project, messages)
    return WorkTaskExecutionResult(
        success=False,
        status=DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
        project_id=project.project_id,
        project=updated_project,
        execution_state=updated_state,
        work_task=human_review_entry,
        messages=messages,
        error_code=DirectorErrorCode.REVIEW_ERROR,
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


def _failure(
    text: str,
    error_code: DirectorErrorCode,
    *,
    project: ProjectState | None,
    execution_state: ExecutionState | None,
    work_task: WorkTaskRegistryEntry | None,
    operation: str,
    retryable: bool,
) -> WorkTaskExecutionResult:
    failed_work_task = work_task
    failed_execution_state = execution_state
    if project is not None:
        failed_work_task, failed_execution_state = _persist_failure_state(
            project,
            execution_state,
            work_task,
            text,
            retryable=retryable,
        )
        _append_failure_log(project, operation, error_code, text)
        errored_project = _persist_project_messages(project, [messenger.error(text)])
    else:
        errored_project = None
    return WorkTaskExecutionResult(
        success=False,
        status=(
            DirectorWorkflowStatus.WAITING_FOR_WORK
            if retryable and failed_work_task is not None
            else DirectorWorkflowStatus.FAILED
        ),
        project_id=project.project_id if project else None,
        project=errored_project or project,
        execution_state=failed_execution_state,
        work_task=failed_work_task,
        messages=[messenger.error(text)],
        error_code=error_code,
    )


def _persist_failure_state(
    project: ProjectState,
    execution_state: ExecutionState | None,
    work_task: WorkTaskRegistryEntry | None,
    text: str,
    *,
    retryable: bool,
) -> tuple[WorkTaskRegistryEntry | None, ExecutionState | None]:
    if work_task is None:
        return work_task, execution_state
    now = utc_now()
    failed_entry = work_task.model_copy(
        update={
            "status": (
                RuntimeTaskStatus.IN_PROGRESS if retryable else RuntimeTaskStatus.FAILED
            ),
            "last_error": text,
            "updated_at": now,
        }
    )
    failed_state = execution_state
    try:
        registry = read_work_task_registry(project)
        write_work_task_registry(
            project,
            update_work_task_entry(registry, failed_entry),
        )
        if execution_state is not None:
            failed_state = execution_state.model_copy(
                update={
                    "workflow_status": (
                        DirectorWorkflowStatus.WAITING_FOR_WORK
                        if retryable
                        else DirectorWorkflowStatus.FAILED
                    ),
                    "task_statuses": {
                        **execution_state.task_statuses,
                        work_task.source_task_id: (
                            RuntimeTaskStatus.IN_PROGRESS
                            if retryable
                            else RuntimeTaskStatus.FAILED
                        ),
                    },
                    "active_work_task_id": work_task.id,
                    "updated_at": now,
                }
            )
            write_execution_state(project, failed_state)
    except ProjectStorageError:
        return work_task, execution_state
    return failed_entry, failed_state


def _append_failure_log(
    project: ProjectState,
    operation: str,
    error_code: DirectorErrorCode,
    text: str,
) -> None:
    try:
        append_project_log(
            project,
            "work-task-execution.log",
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
