"""Application service for the visual-reference generation workflow."""

from collections.abc import Callable

from pydantic import ValidationError

from game_studio.config.image_models import validate_image_model_id
from game_studio.domain.capabilities import CapabilityRegistry, CapabilityType
from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
    WorkTaskRegistry,
    WorkTaskRegistryEntry,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.project import ProjectState, utc_now
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaResult,
    GraphicQaVerdict,
    ImageGenerationRequest,
    ImageGenerationResult,
    VisualAssetRequirementDecision,
    VisualReferenceErrorCode,
    VisualReferenceStatus,
    VisualReferenceWorkflowState,
)
from game_studio.services import messenger
from game_studio.services.capability_registry import (
    CapabilityRegistryError,
    load_capability_registry,
)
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
from game_studio.services.graphic_prompt_writer import (
    GraphicPromptWriterError,
    run_graphic_prompt_writer,
)
from game_studio.services.graphic_qa import GraphicQaError, run_graphic_qa
from game_studio.services.image_generation import (
    ImageGenerationError,
    ImageGenerationProvider,
    generate_image,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    append_project_log,
    project_document_exists,
    read_brief_markdown,
    read_project_binary,
    read_project_document,
    read_project_state,
    write_project_binary,
    write_project_document,
    write_project_state,
)
from game_studio.services.settings_storage import get_image_model
from game_studio.services.visual_asset_requirement import (
    VisualAssetRequirementError,
    run_visual_asset_requirement_decision,
)

VISUAL_REFERENCE_STATE_PATH = "studio/visual-reference-state.json"
VISUAL_REFERENCE_METADATA_PATH = "studio/visual-reference.json"
VISUAL_REFERENCE_IMAGE_PATH = "studio/visual-reference.png"
VISUAL_REFERENCE_PREVIEW_IMAGE_PATH = "studio/reference-image/reference-image.png"
VISUAL_REFERENCE_PREVIEW_METADATA_PATH = "studio/reference-image/reference-image.json"
VISUAL_REFERENCE_LOG = "visual-reference.log"
MAX_VISUAL_REFERENCE_REGENERATIONS = 2

RequirementDecisionCallable = Callable[
    [str, str],
    VisualAssetRequirementDecision,
]
GraphicPromptWriterCallable = Callable[
    [WorkTaskSpec, str, str],
    GraphicPromptResult,
]
ImageGeneratorCallable = Callable[
    [ImageGenerationRequest],
    ImageGenerationResult,
]
GraphicQaCallable = Callable[
    [str, GraphicPromptResult, bytes, str],
    GraphicQaResult,
]
DirectorRunnerCallable = Callable[[str], DirectorResult]


def start_visual_reference_workflow(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    image_model: str | None = None,
    capability_registry: CapabilityRegistry | None = None,
    requirement_decider: RequirementDecisionCallable | None = None,
    prompt_writer: GraphicPromptWriterCallable | None = None,
    image_generator: ImageGeneratorCallable | None = None,
    image_provider: ImageGenerationProvider | None = None,
    graphic_qa: GraphicQaCallable | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Execute one active visual-reference workflow work task."""
    project: ProjectState | None = None
    execution_state: ExecutionState | None = None
    work_task_entry: WorkTaskRegistryEntry | None = None
    try:
        project = read_project_state(project_id)
        execution_state = _require_execution_state(project)
        registry = read_work_task_registry(project)
        work_task_entry = _require_work_task(registry, work_task_id)
        work_task = read_work_task_spec(project, work_task_entry)
        _validate_active_visual_workflow(
            execution_state=execution_state,
            work_task_entry=work_task_entry,
            work_task=work_task,
            capability_registry=capability_registry or load_capability_registry(),
        )
        selected_image_model = validate_image_model_id(image_model or get_image_model())

        work_task_entry = _mark_work_task_in_progress(
            project,
            registry,
            work_task_entry,
        )
        registry = read_work_task_registry(project)
        state = _new_state(project, work_task, selected_image_model)
        messages = [
            messenger.progress(
                f"Starting visual reference workflow for {work_task.id}. "
                f"Image model: {selected_image_model}."
            )
        ]
        brief_markdown = read_brief_markdown(project)
        visual_design = _read_required_artifact(project, "visual-design.md")
        context = _build_project_context(project, work_task)

        decision = _decide_requirement(
            brief_markdown=brief_markdown,
            visual_design_markdown=visual_design,
            model_selection=model_selection,
            decider=requirement_decider,
        )
        state = _persist_visual_state(
            project,
            state.model_copy(
                update={
                    "requirement_decision": decision,
                    "updated_at": utc_now(),
                }
            ),
        )
        messages.append(
            messenger.progress(f"Visual reference decision: {decision.reason}")
        )
        if not decision.required:
            state = _persist_visual_state(
                project,
                state.model_copy(
                    update={
                        "status": VisualReferenceStatus.NOT_REQUIRED,
                        "last_error": None,
                        "updated_at": utc_now(),
                    }
                ),
            )
            messages.append(
                messenger.success(
                    "Visual reference generation is not required for this project."
                )
            )
            return _complete_workflow_task(
                project=project,
                execution_state=execution_state,
                registry=registry,
                work_task_entry=work_task_entry,
                work_task=work_task,
                output_files=[],
                messages=messages,
                model_selection=model_selection,
                capability_registry=capability_registry or load_capability_registry(),
                director_runner=director_runner,
            )

        prompt = _write_prompt(
            work_task=work_task,
            context=context,
            image_model=selected_image_model,
            model_selection=model_selection,
            prompt_writer=prompt_writer,
        )
        state = _persist_visual_state(
            project,
            state.model_copy(
                update={
                    "prompt_result": prompt,
                    "updated_at": utc_now(),
                }
            ),
        )

        attempts_allowed = MAX_VISUAL_REFERENCE_REGENERATIONS + 1
        last_result: ImageGenerationResult | None = None
        last_qa: GraphicQaResult | None = None
        for attempt in range(1, attempts_allowed + 1):
            messages.append(
                messenger.progress(
                    f"Generating visual reference attempt {attempt} of "
                    f"{attempts_allowed}..."
                )
            )
            request = ImageGenerationRequest(
                model_id=selected_image_model,
                prompt=prompt.prompt,
                negative_prompt=prompt.negative_prompt,
                aspect_ratio=prompt.aspect_ratio,
                image_size=prompt.image_size,
            )
            last_result = _generate_image(
                request=request,
                image_generator=image_generator,
                image_provider=image_provider,
            )
            candidate_path = _candidate_path(attempt)
            write_project_binary(project, candidate_path, last_result.image_bytes)
            last_qa = _review_image(
                context=context,
                prompt=prompt,
                image_bytes=last_result.image_bytes,
                mime_type=last_result.mime_type,
                model_selection=model_selection,
                graphic_qa=graphic_qa,
            )
            state = _persist_visual_state(
                project,
                state.model_copy(
                    update={
                        "attempts": attempt,
                        "latest_candidate_path": candidate_path,
                        "last_qa_result": last_qa,
                        "updated_at": utc_now(),
                    }
                ),
            )
            if last_qa.verdict is GraphicQaVerdict.APPROVED:
                output_files = _persist_approved_reference(
                    project=project,
                    state=state,
                    result=last_result,
                    approval_source="graphic_qa",
                )
                messages.append(messenger.success("Graphic QA approved the reference."))
                return _complete_workflow_task(
                    project=project,
                    execution_state=execution_state,
                    registry=registry,
                    work_task_entry=work_task_entry,
                    work_task=work_task,
                    output_files=output_files,
                    messages=messages,
                    model_selection=model_selection,
                    capability_registry=capability_registry
                    or load_capability_registry(),
                    director_runner=director_runner,
                )
            messages.append(
                messenger.warning(f"Graphic QA requested changes: {last_qa.summary}")
            )

        return _wait_for_human_review(
            project=project,
            execution_state=execution_state,
            registry=registry,
            work_task_entry=work_task_entry,
            work_task=work_task,
            state=state.model_copy(
                update={
                    "status": VisualReferenceStatus.WAITING_FOR_HUMAN_REVIEW,
                    "last_error": "Graphic QA did not approve the image after "
                    "the configured retry limit.",
                    "updated_at": utc_now(),
                }
            ),
            messages=[
                *messages,
                messenger.warning(
                    "Visual reference needs human review. Graphic QA did not "
                    "approve the generated candidates after 3 attempts."
                ),
            ],
        )
    except ProjectStorageError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            VisualReferenceErrorCode.STORAGE_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=False,
        )
    except CapabilityRegistryError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.CAPABILITY_ERROR,
            VisualReferenceErrorCode.CAPABILITY_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=False,
        )
    except (ValueError, VisualReferenceWorkflowError) as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.PRECONDITION_FAILED,
            VisualReferenceErrorCode.PRECONDITION_FAILED,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=False,
        )
    except (VisualAssetRequirementError, GraphicPromptWriterError) as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.EXECUTION_ERROR,
            VisualReferenceErrorCode.PROMPT_WRITER_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=True,
        )
    except ImageGenerationError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.EXECUTION_ERROR,
            VisualReferenceErrorCode.IMAGE_GENERATION_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=True,
        )
    except GraphicQaError as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.REVIEW_ERROR,
            VisualReferenceErrorCode.GRAPHIC_QA_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="start_visual_reference_workflow",
            retryable=True,
        )


def approve_visual_reference_candidate(
    project_id: str,
    *,
    work_task_id: str | None = None,
    human_correction_prompt: str | None = None,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Approve the latest generated visual reference candidate manually."""
    project: ProjectState | None = None
    execution_state: ExecutionState | None = None
    work_task_entry: WorkTaskRegistryEntry | None = None
    try:
        project = read_project_state(project_id)
        execution_state = _require_execution_state(project)
        registry = read_work_task_registry(project)
        active_id = work_task_id or execution_state.active_work_task_id
        if active_id is None:
            raise VisualReferenceWorkflowError(
                "No active visual reference task exists."
            )
        work_task_entry = _require_work_task(registry, active_id)
        work_task = read_work_task_spec(project, work_task_entry)
        state = read_visual_reference_state(project)
        if state.latest_candidate_path is None:
            raise VisualReferenceWorkflowError("No visual reference candidate exists.")
        candidate = read_project_binary(project, state.latest_candidate_path)
        write_project_binary(project, VISUAL_REFERENCE_IMAGE_PATH, candidate)
        write_project_binary(project, VISUAL_REFERENCE_PREVIEW_IMAGE_PATH, candidate)
        state = _persist_visual_state(
            project,
            state.model_copy(
                update={
                    "status": VisualReferenceStatus.APPROVED,
                    "approved_image_path": VISUAL_REFERENCE_PREVIEW_IMAGE_PATH,
                    "metadata_path": VISUAL_REFERENCE_METADATA_PATH,
                    "human_correction_prompt": human_correction_prompt,
                    "last_error": None,
                    "updated_at": utc_now(),
                }
            ),
        )
        _write_metadata(project, state, approval_source="human")
        return _complete_workflow_task(
            project=project,
            execution_state=execution_state,
            registry=registry,
            work_task_entry=work_task_entry,
            work_task=work_task,
            output_files=[
                "visual-reference.png",
                "visual-reference.json",
                "reference-image/reference-image.png",
                "reference-image/reference-image.json",
            ],
            messages=[
                messenger.success(
                    "Human approved the latest visual reference candidate."
                )
            ],
            model_selection=model_selection,
            capability_registry=capability_registry or load_capability_registry(),
            director_runner=director_runner,
        )
    except (ProjectStorageError, ValidationError, ValueError) as error:
        return _failure(
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            VisualReferenceErrorCode.STORAGE_ERROR,
            project=project,
            execution_state=execution_state,
            work_task=work_task_entry,
            operation="approve_visual_reference_candidate",
            retryable=False,
        )


def read_visual_reference_state(project: ProjectState) -> VisualReferenceWorkflowState:
    """Read persisted visual-reference workflow state."""
    try:
        content = read_project_document(project, VISUAL_REFERENCE_STATE_PATH)
        return VisualReferenceWorkflowState.model_validate_json(content)
    except (ProjectStorageError, ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read visual reference state.") from error


class VisualReferenceWorkflowError(RuntimeError):
    """Raised when visual-reference workflow preconditions fail."""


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


def _validate_active_visual_workflow(
    *,
    execution_state: ExecutionState,
    work_task_entry: WorkTaskRegistryEntry,
    work_task: WorkTaskSpec,
    capability_registry: CapabilityRegistry,
) -> None:
    if execution_state.active_work_task_id != work_task_entry.id:
        raise VisualReferenceWorkflowError("Only the active work task can be executed.")
    if work_task_entry.status not in {
        RuntimeTaskStatus.READY,
        RuntimeTaskStatus.IN_PROGRESS,
    }:
        raise VisualReferenceWorkflowError(
            f"Work task {work_task_entry.id} is not ready for execution."
        )
    capability = capability_registry.require(work_task.assigned_capability)
    if capability.type is not CapabilityType.WORKFLOW:
        raise VisualReferenceWorkflowError(
            f"Capability {capability.name} is not a workflow."
        )
    if capability.name != "visual_reference_workflow":
        raise VisualReferenceWorkflowError(
            f"Workflow {capability.name} is not supported by this executor."
        )


def _mark_work_task_in_progress(
    project: ProjectState,
    registry: WorkTaskRegistry,
    work_task_entry: WorkTaskRegistryEntry,
) -> WorkTaskRegistryEntry:
    updated = work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.IN_PROGRESS,
            "last_error": None,
            "updated_at": utc_now(),
        }
    )
    write_work_task_registry(project, update_work_task_entry(registry, updated))
    return updated


def _new_state(
    project: ProjectState,
    work_task: WorkTaskSpec,
    image_model: str,
) -> VisualReferenceWorkflowState:
    if project_document_exists(project, VISUAL_REFERENCE_STATE_PATH):
        try:
            existing = read_visual_reference_state(project)
            if existing.work_task_id == work_task.id:
                return existing.model_copy(
                    update={
                        "status": VisualReferenceStatus.RUNNING,
                        "image_model": image_model,
                        "last_error": None,
                        "updated_at": utc_now(),
                    }
                )
        except ProjectStorageError:
            pass
    return VisualReferenceWorkflowState(
        project_id=project.project_id,
        work_task_id=work_task.id,
        source_task_id=work_task.source_task_id,
        status=VisualReferenceStatus.RUNNING,
        max_regenerations=MAX_VISUAL_REFERENCE_REGENERATIONS,
        image_model=image_model,
    )


def _read_required_artifact(project: ProjectState, artifact_name: str) -> str:
    if artifact_name == "project-brief.md":
        return read_brief_markdown(project)
    if artifact_name == "production-plan.json":
        return read_project_document(project, project.document_paths.production_plan)
    return read_project_document(project, f"studio/{artifact_name}")


def _build_project_context(project: ProjectState, work_task: WorkTaskSpec) -> str:
    parts = ["PROJECT BRIEF", read_brief_markdown(project)]
    for artifact_name in work_task.required_inputs:
        if artifact_name == "project-brief.md":
            continue
        try:
            parts.extend(
                [
                    artifact_name.upper(),
                    _read_required_artifact(project, artifact_name),
                ]
            )
        except ProjectStorageError:
            continue
    return "\n\n".join(parts)


def _decide_requirement(
    *,
    brief_markdown: str,
    visual_design_markdown: str,
    model_selection: LlmModelSelection | None,
    decider: RequirementDecisionCallable | None,
) -> VisualAssetRequirementDecision:
    if decider is not None:
        return decider(brief_markdown, visual_design_markdown)
    return run_visual_asset_requirement_decision(
        project_brief_markdown=brief_markdown,
        visual_design_markdown=visual_design_markdown,
        model_selection=model_selection,
    )


def _write_prompt(
    *,
    work_task: WorkTaskSpec,
    context: str,
    image_model: str,
    model_selection: LlmModelSelection | None,
    prompt_writer: GraphicPromptWriterCallable | None,
) -> GraphicPromptResult:
    if prompt_writer is not None:
        return prompt_writer(work_task, context, image_model)
    return run_graphic_prompt_writer(
        work_task=work_task,
        project_context=context,
        image_model=image_model,
        model_selection=model_selection,
    )


def _generate_image(
    *,
    request: ImageGenerationRequest,
    image_generator: ImageGeneratorCallable | None,
    image_provider: ImageGenerationProvider | None,
) -> ImageGenerationResult:
    if image_generator is not None:
        return image_generator(request)
    return generate_image(request, provider=image_provider)


def _review_image(
    *,
    context: str,
    prompt: GraphicPromptResult,
    image_bytes: bytes,
    mime_type: str,
    model_selection: LlmModelSelection | None,
    graphic_qa: GraphicQaCallable | None,
) -> GraphicQaResult:
    if graphic_qa is not None:
        return graphic_qa(context, prompt, image_bytes, mime_type)
    return run_graphic_qa(
        project_context=context,
        prompt_result=prompt,
        image_bytes=image_bytes,
        mime_type=mime_type,
        model_selection=model_selection,
    )


def _candidate_path(attempt: int) -> str:
    return f"studio/visual-reference-candidates/attempt-{attempt:02d}.png"


def _persist_visual_state(
    project: ProjectState,
    state: VisualReferenceWorkflowState,
) -> VisualReferenceWorkflowState:
    write_project_document(
        project,
        VISUAL_REFERENCE_STATE_PATH,
        state.model_dump_json(indent=2),
    )
    return state


def _persist_approved_reference(
    *,
    project: ProjectState,
    state: VisualReferenceWorkflowState,
    result: ImageGenerationResult,
    approval_source: str,
) -> list[str]:
    write_project_binary(project, VISUAL_REFERENCE_IMAGE_PATH, result.image_bytes)
    write_project_binary(
        project,
        VISUAL_REFERENCE_PREVIEW_IMAGE_PATH,
        result.image_bytes,
    )
    approved_state = _persist_visual_state(
        project,
        state.model_copy(
            update={
                "status": VisualReferenceStatus.APPROVED,
                "approved_image_path": VISUAL_REFERENCE_PREVIEW_IMAGE_PATH,
                "metadata_path": VISUAL_REFERENCE_METADATA_PATH,
                "last_error": None,
                "updated_at": utc_now(),
            }
        ),
    )
    _write_metadata(project, approved_state, approval_source=approval_source)
    return [
        "visual-reference.png",
        "visual-reference.json",
        "reference-image/reference-image.png",
        "reference-image/reference-image.json",
    ]


def _write_metadata(
    project: ProjectState,
    state: VisualReferenceWorkflowState,
    *,
    approval_source: str,
) -> None:
    metadata = {
        "document_type": "visual_reference",
        "version": 1,
        "project_id": project.project_id,
        "work_task_id": state.work_task_id,
        "source_task_id": state.source_task_id,
        "image_path": VISUAL_REFERENCE_PREVIEW_IMAGE_PATH,
        "legacy_image_path": VISUAL_REFERENCE_IMAGE_PATH,
        "latest_candidate_path": state.latest_candidate_path,
        "image_model": state.image_model,
        "attempts": state.attempts,
        "approval_source": approval_source,
        "prompt": state.prompt_result.model_dump(mode="json")
        if state.prompt_result
        else None,
        "qa": state.last_qa_result.model_dump(mode="json")
        if state.last_qa_result
        else None,
        "created_at": utc_now().isoformat(),
    }
    import json

    write_project_document(
        project,
        VISUAL_REFERENCE_METADATA_PATH,
        json.dumps(metadata, indent=2),
    )
    write_project_document(
        project,
        VISUAL_REFERENCE_PREVIEW_METADATA_PATH,
        json.dumps(metadata, indent=2),
    )


def _complete_workflow_task(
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
        f"- {work_task.id} completed visual reference workflow.",
    )
    messages.append(messenger.success(f"{work_task.id} completed."))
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


def _wait_for_human_review(
    *,
    project: ProjectState,
    execution_state: ExecutionState,
    registry: WorkTaskRegistry,
    work_task_entry: WorkTaskRegistryEntry,
    work_task: WorkTaskSpec,
    state: VisualReferenceWorkflowState,
    messages: list,
) -> WorkTaskExecutionResult:
    persisted_state = _persist_visual_state(project, state)
    now = utc_now()
    review_entry = work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            "output_files": [],
            "last_error": persisted_state.last_error,
            "updated_at": now,
        }
    )
    updated_state = execution_state.model_copy(
        update={
            "workflow_status": DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
            "task_statuses": {
                **execution_state.task_statuses,
                work_task.source_task_id: RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            },
            "active_work_task_id": work_task.id,
            "updated_at": now,
        }
    )
    write_work_task_registry(project, update_work_task_entry(registry, review_entry))
    write_execution_state(project, updated_state)
    updated_project = _persist_project_messages(project, messages)
    return WorkTaskExecutionResult(
        success=False,
        status=DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
        project_id=project.project_id,
        project=updated_project,
        execution_state=updated_state,
        work_task=review_entry,
        messages=messages,
        error_code=DirectorErrorCode.REVIEW_ERROR,
    )


def _failure(
    text: str,
    director_error_code: DirectorErrorCode,
    visual_error_code: VisualReferenceErrorCode,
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
        _append_failure_log(project, operation, visual_error_code, text)
        project = _persist_project_messages(project, [messenger.error(text)])
    return WorkTaskExecutionResult(
        success=False,
        status=(
            DirectorWorkflowStatus.WAITING_FOR_WORK
            if retryable and failed_work_task is not None
            else DirectorWorkflowStatus.FAILED
        ),
        project_id=project.project_id if project else None,
        project=project,
        execution_state=failed_execution_state,
        work_task=failed_work_task,
        messages=[messenger.error(text)],
        error_code=director_error_code,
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


def _append_failure_log(
    project: ProjectState,
    operation: str,
    error_code: VisualReferenceErrorCode,
    text: str,
) -> None:
    try:
        append_project_log(
            project,
            VISUAL_REFERENCE_LOG,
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
