"""Workflow service for individual visual asset production."""

from collections.abc import Callable

from pydantic import ValidationError

from game_studio.config.image_models import validate_image_model_id
from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.director import (
    DirectorErrorCode,
    DirectorWorkflowStatus,
    RuntimeTaskStatus,
    WorkTaskComplexity,
    WorkTaskExecutionResult,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.project import ProjectState, utc_now
from game_studio.domain.visual_assets import (
    AssetApprovalSource,
    AssetManifest,
    AssetManifestStatus,
    AssetProductionErrorCode,
    AssetTask,
    AssetTaskStatus,
)
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaResult,
    GraphicQaVerdict,
    ImageGenerationRequest,
    ImageGenerationResult,
)
from game_studio.services import messenger
from game_studio.services.asset_task_creator import (
    AssetTaskCreatorError,
    run_asset_task_creator,
)
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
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
    project_binary_exists,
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
from game_studio.services.workflow_task_runtime import (
    DirectorRunnerCallable,
    WorkflowTaskRuntime,
    WorkflowTaskRuntimeError,
    complete_workflow_task,
    fail_workflow_task,
    load_active_workflow_task,
    mark_workflow_task_in_progress,
)
from game_studio.validation.visual_assets import (
    AssetManifestValidationError,
    validate_asset_manifest,
    validate_repository_asset_path,
)

ASSET_MANIFEST_PATH = "studio/asset-manifest.json"
ASSET_MANIFEST_OUTPUT = "asset-manifest.json"
ASSET_PRODUCTION_LOG = "asset-production.log"
VISUAL_REFERENCE_IMAGE_PATH = "studio/visual-reference.png"
VISUAL_REFERENCE_METADATA_PATH = "studio/visual-reference.json"
MAX_ASSET_REGENERATIONS = 2

AssetTaskCreatorCallable = Callable[
    [str, str, str, str],
    AssetManifest,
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
    [str, GraphicPromptResult, bytes, str, bytes | None, str | None],
    GraphicQaResult,
]


class AssetProductionWorkflowError(RuntimeError):
    """Raised when asset production cannot continue safely."""


def start_asset_production_workflow(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    image_model: str | None = None,
    capability_registry: CapabilityRegistry | None = None,
    asset_task_creator: AssetTaskCreatorCallable | None = None,
    prompt_writer: GraphicPromptWriterCallable | None = None,
    image_generator: ImageGeneratorCallable | None = None,
    image_provider: ImageGenerationProvider | None = None,
    graphic_qa: GraphicQaCallable | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Execute one asset-production workflow work task."""
    runtime: WorkflowTaskRuntime | None = None
    asset_id: str | None = None
    try:
        runtime = load_active_workflow_task(
            project_id,
            work_task_id,
            "asset_production_workflow",
            capability_registry=capability_registry,
        )
        runtime = mark_workflow_task_in_progress(runtime)
        selected_image_model = validate_image_model_id(image_model or get_image_model())
        _validate_required_documents(runtime.project)
        manifest = _read_or_create_manifest(
            runtime=runtime,
            model_selection=model_selection,
            asset_task_creator=asset_task_creator,
        )
        messages = [
            messenger.progress(
                f"Starting asset production for {runtime.work_task.id}. "
                f"Image model: {selected_image_model}."
            )
        ]
        if not manifest.assets:
            manifest = _persist_manifest(
                runtime.project,
                manifest.model_copy(
                    update={
                        "status": AssetManifestStatus.COMPLETED,
                        "last_error": None,
                        "updated_at": utc_now(),
                    }
                ),
            )
            messages.append(
                messenger.success(
                    "No generated image assets are required for this project."
                )
            )
            return _complete_asset_workflow(
                runtime,
                manifest,
                messages,
                model_selection=model_selection,
                director_runner=director_runner,
            )

        reference_bytes = _read_reference_if_available(runtime.project)
        completed_paths: list[str] = []
        while True:
            current = _first_unfinished_asset(manifest)
            if current is None:
                manifest = _persist_manifest(
                    runtime.project,
                    manifest.model_copy(
                        update={
                            "status": AssetManifestStatus.COMPLETED,
                            "last_error": None,
                            "updated_at": utc_now(),
                        }
                    ),
                )
                messages.append(messenger.success("All visual assets are approved."))
                return _complete_asset_workflow(
                    runtime,
                    manifest,
                    messages,
                    model_selection=model_selection,
                    director_runner=director_runner,
                )
            asset_id = current.id
            messages.append(
                messenger.progress(
                    f"Generating {current.id}: {current.name} "
                    f"(attempt {current.attempts + 1} of "
                    f"{current.max_regenerations + 1})."
                )
            )
            result, prompt, qa = _generate_and_review_asset(
                runtime=runtime,
                asset=current,
                image_model=selected_image_model,
                reference_bytes=reference_bytes,
                model_selection=model_selection,
                prompt_writer=prompt_writer,
                image_generator=image_generator,
                image_provider=image_provider,
                graphic_qa=graphic_qa,
            )
            current = _record_attempt(
                runtime.project,
                manifest,
                current,
                result,
                prompt,
                qa,
            )
            if qa.verdict is GraphicQaVerdict.APPROVED:
                current = _approve_asset(
                    runtime.project,
                    current,
                    result.image_bytes,
                    approval_source=AssetApprovalSource.GRAPHIC_QA,
                )
                completed_paths.append(current.output_path)
                manifest = _replace_asset(runtime.project, manifest, current)
                messages.append(messenger.success(f"{current.id} approved."))
                continue
            manifest = _replace_asset(runtime.project, manifest, current)
            messages.append(
                messenger.warning(
                    f"{current.id} requires visual correction: {qa.summary}"
                )
            )
            if current.attempts > current.max_regenerations:
                return _wait_for_human_review(
                    runtime=runtime,
                    manifest=manifest,
                    asset=current,
                    messages=[
                        *messages,
                        messenger.warning(
                            f"{current.id} needs human review after "
                            f"{current.attempts} attempts."
                        ),
                    ],
                )
    except ProjectStorageError as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            AssetProductionErrorCode.STORAGE_ERROR,
            operation="start_asset_production_workflow",
            asset_id=asset_id,
            retryable=False,
        )
    except (
        WorkflowTaskRuntimeError,
        AssetProductionWorkflowError,
        AssetManifestValidationError,
        ValueError,
    ) as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.PRECONDITION_FAILED,
            AssetProductionErrorCode.PRECONDITION_FAILED,
            operation="start_asset_production_workflow",
            asset_id=asset_id,
            retryable=False,
        )
    except (AssetTaskCreatorError, GraphicPromptWriterError) as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.EXECUTION_ERROR,
            AssetProductionErrorCode.PROMPT_WRITER_ERROR,
            operation="start_asset_production_workflow",
            asset_id=asset_id,
            retryable=True,
        )
    except ImageGenerationError as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.EXECUTION_ERROR,
            AssetProductionErrorCode.IMAGE_GENERATION_ERROR,
            operation="start_asset_production_workflow",
            asset_id=asset_id,
            retryable=True,
        )
    except GraphicQaError as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.REVIEW_ERROR,
            AssetProductionErrorCode.GRAPHIC_QA_ERROR,
            operation="start_asset_production_workflow",
            asset_id=asset_id,
            retryable=True,
        )


def approve_asset_candidate(
    project_id: str,
    *,
    work_task_id: str | None = None,
    human_correction_prompt: str | None = None,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Approve the latest generated candidate for the current asset."""
    runtime: WorkflowTaskRuntime | None = None
    try:
        project = read_project_state(project_id)
        execution_state = read_execution_state(project)
        if execution_state is None:
            raise ProjectStorageError("Director execution state is missing.")
        active_id = work_task_id or execution_state.active_work_task_id
        if active_id is None:
            raise AssetProductionWorkflowError(
                "No active asset-production task exists."
            )
        registry = read_work_task_registry(project)
        entry = next((task for task in registry.tasks if task.id == active_id), None)
        if entry is None:
            raise ProjectStorageError(f"Work task not found: {active_id}.")
        work_task_id_to_load = active_id
        if entry.status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW:
            active_entry = entry.model_copy(
                update={"status": RuntimeTaskStatus.IN_PROGRESS}
            )
            write_work_task_registry(
                project,
                update_work_task_entry(registry, active_entry),
            )
        runtime = load_active_workflow_task(
            project_id,
            work_task_id_to_load,
            "asset_production_workflow",
            capability_registry=capability_registry,
        )
        manifest = read_asset_manifest(runtime.project)
        asset = _first_human_review_asset(manifest)
        if asset is None or asset.latest_candidate_path is None:
            raise AssetProductionWorkflowError(
                "No asset candidate is waiting for review."
            )
        candidate = read_project_binary(runtime.project, asset.latest_candidate_path)
        approved = _approve_asset(
            runtime.project,
            asset.model_copy(
                update={"human_correction_prompt": human_correction_prompt}
            ),
            candidate,
            approval_source=AssetApprovalSource.HUMAN,
        )
        manifest = _replace_asset(runtime.project, manifest, approved)
        messages = [
            messenger.success(f"Human approved {approved.id}: {approved.name}.")
        ]
        if _first_unfinished_asset(manifest) is None:
            manifest = _persist_manifest(
                runtime.project,
                manifest.model_copy(
                    update={
                        "status": AssetManifestStatus.COMPLETED,
                        "last_error": None,
                        "updated_at": utc_now(),
                    }
                ),
            )
            messages.append(messenger.success("All visual assets are approved."))
            return _complete_asset_workflow(
                runtime,
                manifest,
                messages,
                model_selection=model_selection,
                director_runner=director_runner,
            )
            runtime = mark_workflow_task_in_progress(runtime)
        continuation = start_asset_production_workflow(
            project_id,
            runtime.work_task.id,
            model_selection=model_selection,
            capability_registry=capability_registry,
            director_runner=director_runner,
        )
        return continuation.model_copy(
            update={"messages": [*messages, *continuation.messages]}
        )
    except (ProjectStorageError, ValidationError, ValueError) as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            AssetProductionErrorCode.STORAGE_ERROR,
            operation="approve_asset_candidate",
            retryable=False,
        )


def request_asset_regeneration(
    project_id: str,
    *,
    work_task_id: str | None = None,
    human_correction_prompt: str,
) -> WorkTaskExecutionResult:
    """Make a human-reviewed asset retryable with extra prompt feedback."""
    runtime: WorkflowTaskRuntime | None = None
    try:
        project = read_project_state(project_id)
        execution_state = read_execution_state(project)
        if execution_state is None:
            raise ProjectStorageError("Director execution state is missing.")
        active_id = work_task_id or execution_state.active_work_task_id
        if active_id is None:
            raise AssetProductionWorkflowError(
                "No active asset-production task exists."
            )
        registry = read_work_task_registry(project)
        entry = next((task for task in registry.tasks if task.id == active_id), None)
        if entry is None:
            raise ProjectStorageError(f"Work task not found: {active_id}.")
        if entry.status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW:
            updated_entry = entry.model_copy(
                update={
                    "status": RuntimeTaskStatus.IN_PROGRESS,
                    "last_error": None,
                    "updated_at": utc_now(),
                }
            )
            write_work_task_registry(
                project,
                update_work_task_entry(registry, updated_entry),
            )
        runtime = load_active_workflow_task(
            project_id,
            active_id,
            "asset_production_workflow",
        )
        manifest = read_asset_manifest(runtime.project)
        asset = _first_human_review_asset(manifest)
        if asset is None:
            raise AssetProductionWorkflowError("No asset is waiting for review.")
        updated_asset = asset.model_copy(
            update={
                "status": AssetTaskStatus.PENDING,
                "max_regenerations": asset.max_regenerations + 1,
                "human_correction_prompt": human_correction_prompt,
                "updated_at": utc_now(),
            }
        )
        _replace_asset(runtime.project, manifest, updated_asset)
        updated_entry = entry.model_copy(
            update={
                "status": RuntimeTaskStatus.IN_PROGRESS,
                "last_error": None,
                "updated_at": utc_now(),
            }
        )
        write_work_task_registry(
            project,
            update_work_task_entry(registry, updated_entry),
        )
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            project_id=project_id,
            messages=[
                messenger.progress(
                    f"{asset.id} is ready for another generation attempt."
                )
            ],
            work_task=updated_entry,
        )
    except (ProjectStorageError, ValidationError, ValueError) as error:
        return _failure(
            runtime,
            _safe_error_text(error),
            DirectorErrorCode.STORAGE_ERROR,
            AssetProductionErrorCode.STORAGE_ERROR,
            operation="request_asset_regeneration",
            retryable=False,
        )


def read_asset_manifest(project: ProjectState) -> AssetManifest:
    """Read the persisted asset manifest."""
    try:
        content = read_project_document(project, ASSET_MANIFEST_PATH)
        manifest = AssetManifest.model_validate_json(content)
        validate_asset_manifest(manifest)
        return manifest
    except (ProjectStorageError, ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read asset manifest.") from error


def _validate_required_documents(project: ProjectState) -> None:
    required_paths = [
        project.project_brief.path,
        "studio/game-design.md",
        "studio/visual-design.md",
    ]
    missing = [
        path for path in required_paths if not project_document_exists(project, path)
    ]
    if missing:
        raise AssetProductionWorkflowError(
            "Asset production is missing required documents: " + ", ".join(missing)
        )


def _read_or_create_manifest(
    *,
    runtime: WorkflowTaskRuntime,
    model_selection: LlmModelSelection | None,
    asset_task_creator: AssetTaskCreatorCallable | None,
) -> AssetManifest:
    if project_document_exists(runtime.project, ASSET_MANIFEST_PATH):
        return read_asset_manifest(runtime.project)
    visual_design = read_project_document(runtime.project, "studio/visual-design.md")
    game_design = read_project_document(runtime.project, "studio/game-design.md")
    reference_metadata = _read_optional(runtime.project, VISUAL_REFERENCE_METADATA_PATH)
    brief = read_brief_markdown(runtime.project)
    if asset_task_creator is not None:
        manifest = asset_task_creator(
            visual_design,
            game_design,
            reference_metadata,
            brief,
        )
    else:
        manifest = run_asset_task_creator(
            project_id=runtime.project.project_id,
            work_task_id=runtime.work_task.id,
            source_task_id=runtime.work_task.source_task_id,
            visual_design_markdown=visual_design,
            game_design_markdown=game_design,
            visual_reference_metadata=reference_metadata,
            project_brief_markdown=brief,
            model_selection=model_selection,
        )
    manifest = manifest.model_copy(
        update={
            "project_id": runtime.project.project_id,
            "work_task_id": runtime.work_task.id,
            "source_task_id": runtime.work_task.source_task_id,
            "status": (
                AssetManifestStatus.COMPLETED
                if not manifest.assets
                else AssetManifestStatus.IN_PROGRESS
            ),
            "updated_at": utc_now(),
        }
    )
    validate_asset_manifest(manifest)
    return _persist_manifest(runtime.project, manifest)


def _first_unfinished_asset(manifest: AssetManifest) -> AssetTask | None:
    for asset in manifest.assets:
        if asset.status in {
            AssetTaskStatus.PENDING,
            AssetTaskStatus.IN_PROGRESS,
        }:
            return asset
    return None


def _first_human_review_asset(manifest: AssetManifest) -> AssetTask | None:
    for asset in manifest.assets:
        if asset.status is AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW:
            return asset
    return None


def _generate_and_review_asset(
    *,
    runtime: WorkflowTaskRuntime,
    asset: AssetTask,
    image_model: str,
    reference_bytes: bytes | None,
    model_selection: LlmModelSelection | None,
    prompt_writer: GraphicPromptWriterCallable | None,
    image_generator: ImageGeneratorCallable | None,
    image_provider: ImageGenerationProvider | None,
    graphic_qa: GraphicQaCallable | None,
) -> tuple[ImageGenerationResult, GraphicPromptResult, GraphicQaResult]:
    context = _build_asset_context(runtime.project, asset)
    prompt = _write_prompt(
        work_task=_asset_prompt_work_task(runtime.work_task, asset),
        context=context,
        image_model=image_model,
        model_selection=model_selection,
        prompt_writer=prompt_writer,
    )
    request = ImageGenerationRequest(
        model_id=image_model,
        prompt=prompt.prompt,
        negative_prompt=prompt.negative_prompt,
        aspect_ratio=prompt.aspect_ratio,
        image_size=prompt.image_size,
        reference_image_bytes=reference_bytes if asset.reference_required else None,
        reference_image_mime_type="image/png",
        reference_image_path=VISUAL_REFERENCE_IMAGE_PATH
        if asset.reference_required and reference_bytes is not None
        else None,
        reference_required=asset.reference_required,
    )
    result = _generate_image(
        request=request,
        image_generator=image_generator,
        image_provider=image_provider,
    )
    qa = _review_image(
        context=context,
        prompt=prompt,
        image_bytes=result.image_bytes,
        mime_type=result.mime_type,
        reference_bytes=reference_bytes if asset.reference_required else None,
        model_selection=model_selection,
        graphic_qa=graphic_qa,
    )
    return result, prompt, qa


def _asset_prompt_work_task(work_task: WorkTaskSpec, asset: AssetTask) -> WorkTaskSpec:
    return WorkTaskSpec(
        id=work_task.id,
        title=f"Generate {asset.name}",
        source_task_id=work_task.source_task_id,
        assigned_capability="graphic_prompt_writer",
        goal=f"Create one game_asset image prompt for {asset.name}.",
        summary=asset.description,
        instructions=[
            "Create a provider-ready prompt for exactly this asset.",
            "Keep the asset consistent with the approved visual reference.",
            "Do not redesign the approved visual direction or gameplay.",
        ],
        required_inputs=work_task.required_inputs,
        expected_outputs=[asset.output_path],
        acceptance_criteria=asset.requirements or ["The asset matches its purpose."],
        constraints=[asset.purpose, "intended_use=game_asset"],
        estimated_complexity=WorkTaskComplexity.SMALL,
        estimated_effort=2,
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
    reference_bytes: bytes | None,
    model_selection: LlmModelSelection | None,
    graphic_qa: GraphicQaCallable | None,
) -> GraphicQaResult:
    if graphic_qa is not None:
        return graphic_qa(
            context,
            prompt,
            image_bytes,
            mime_type,
            reference_bytes,
            "image/png",
        )
    return run_graphic_qa(
        project_context=context,
        prompt_result=prompt,
        image_bytes=image_bytes,
        mime_type=mime_type,
        reference_image_bytes=reference_bytes,
        reference_mime_type="image/png" if reference_bytes is not None else None,
        model_selection=model_selection,
    )


def _record_attempt(
    project: ProjectState,
    manifest: AssetManifest,
    asset: AssetTask,
    result: ImageGenerationResult,
    prompt: GraphicPromptResult,
    qa: GraphicQaResult,
) -> AssetTask:
    attempt = asset.attempts + 1
    candidate_path = f"studio/asset-candidates/{asset.id}/attempt-{attempt:02d}.png"
    write_project_binary(project, candidate_path, result.image_bytes)
    metadata_path = f"studio/asset-candidates/{asset.id}/attempt-{attempt:02d}.json"
    metadata = {
        "asset_id": asset.id,
        "candidate_path": candidate_path,
        "model_id": result.model_id,
        "prompt": prompt.model_dump(mode="json"),
        "qa": qa.model_dump(mode="json"),
        "created_at": utc_now().isoformat(),
    }
    import json

    write_project_document(project, metadata_path, json.dumps(metadata, indent=2))
    updated = asset.model_copy(
        update={
            "status": (
                AssetTaskStatus.COMPLETED
                if qa.verdict is GraphicQaVerdict.APPROVED
                else AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW
                if attempt > asset.max_regenerations
                else AssetTaskStatus.PENDING
            ),
            "attempts": attempt,
            "latest_candidate_path": candidate_path,
            "prompt_result": prompt,
            "last_qa_result": qa,
            "model_id": result.model_id,
            "updated_at": utc_now(),
        }
    )
    return _replace_asset(project, manifest, updated).assets[
        _asset_index(manifest, asset.id)
    ]


def _approve_asset(
    project: ProjectState,
    asset: AssetTask,
    image_bytes: bytes,
    *,
    approval_source: AssetApprovalSource,
) -> AssetTask:
    validate_repository_asset_path(asset.output_path)
    write_project_binary(project, asset.output_path, image_bytes)
    return asset.model_copy(
        update={
            "status": AssetTaskStatus.COMPLETED,
            "approved_path": asset.output_path,
            "approval_source": approval_source,
            "updated_at": utc_now(),
        }
    )


def _replace_asset(
    project: ProjectState,
    manifest: AssetManifest,
    asset: AssetTask,
) -> AssetManifest:
    index = _asset_index(manifest, asset.id)
    assets = [*manifest.assets]
    assets[index] = asset
    updated = manifest.model_copy(
        update={
            "assets": assets,
            "status": (
                AssetManifestStatus.WAITING_FOR_HUMAN_REVIEW
                if asset.status is AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW
                else AssetManifestStatus.IN_PROGRESS
            ),
            "updated_at": utc_now(),
        }
    )
    validate_asset_manifest(updated)
    return _persist_manifest(project, updated)


def _asset_index(manifest: AssetManifest, asset_id: str) -> int:
    for index, asset in enumerate(manifest.assets):
        if asset.id == asset_id:
            return index
    raise AssetProductionWorkflowError(f"Asset not found: {asset_id}.")


def _complete_asset_workflow(
    runtime: WorkflowTaskRuntime,
    manifest: AssetManifest,
    messages: list,
    *,
    model_selection: LlmModelSelection | None,
    director_runner: DirectorRunnerCallable | None,
) -> WorkTaskExecutionResult:
    output_files = [ASSET_MANIFEST_OUTPUT]
    output_files.extend(
        asset.output_path
        for asset in manifest.assets
        if asset.approved_path is not None
    )
    return complete_workflow_task(
        runtime,
        output_files=output_files,
        messages=messages,
        model_selection=model_selection,
        director_runner=director_runner,
        diary_entry=f"- {runtime.work_task.id} completed visual asset production.",
    )


def _wait_for_human_review(
    *,
    runtime: WorkflowTaskRuntime,
    manifest: AssetManifest,
    asset: AssetTask,
    messages: list,
) -> WorkTaskExecutionResult:
    now = utc_now()
    registry = read_work_task_registry(runtime.project)
    review_entry = runtime.work_task_entry.model_copy(
        update={
            "status": RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            "last_error": f"{asset.id} requires human visual review.",
            "updated_at": now,
        }
    )
    updated_state = runtime.execution_state.model_copy(
        update={
            "workflow_status": DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
            "task_statuses": {
                **runtime.execution_state.task_statuses,
                runtime.work_task.source_task_id: (
                    RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
                ),
            },
            "active_work_task_id": runtime.work_task.id,
            "updated_at": now,
        }
    )
    write_work_task_registry(
        runtime.project,
        update_work_task_entry(registry, review_entry),
    )
    write_execution_state(runtime.project, updated_state)
    _persist_project_messages(runtime.project, messages)
    return WorkTaskExecutionResult(
        success=False,
        status=DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW,
        project_id=runtime.project.project_id,
        execution_state=updated_state,
        work_task=review_entry,
        messages=messages,
        error_code=DirectorErrorCode.REVIEW_ERROR,
    )


def _persist_manifest(project: ProjectState, manifest: AssetManifest) -> AssetManifest:
    validate_asset_manifest(manifest)
    write_project_document(
        project,
        ASSET_MANIFEST_PATH,
        manifest.model_dump_json(indent=2),
    )
    return manifest


def _read_reference_if_available(project: ProjectState) -> bytes | None:
    if not project_binary_exists(project, VISUAL_REFERENCE_IMAGE_PATH):
        return None
    return read_project_binary(project, VISUAL_REFERENCE_IMAGE_PATH)


def _read_optional(project: ProjectState, path: str) -> str:
    if not project_document_exists(project, path):
        return "{}"
    return read_project_document(project, path)


def _build_asset_context(project: ProjectState, asset: AssetTask) -> str:
    return "\n\n".join(
        [
            "PROJECT BRIEF",
            read_brief_markdown(project),
            "GAME DESIGN",
            read_project_document(project, "studio/game-design.md"),
            "VISUAL DESIGN",
            read_project_document(project, "studio/visual-design.md"),
            "APPROVED VISUAL REFERENCE METADATA",
            _read_optional(project, VISUAL_REFERENCE_METADATA_PATH),
            "ASSET TASK",
            asset.model_dump_json(indent=2),
            "REFERENCE NOTE",
            "Use studio/visual-reference.png as immutable style reference "
            "when attached.",
        ]
    )


def _failure(
    runtime: WorkflowTaskRuntime | None,
    text: str,
    director_error_code: DirectorErrorCode,
    asset_error_code: AssetProductionErrorCode,
    *,
    operation: str,
    asset_id: str | None = None,
    retryable: bool,
) -> WorkTaskExecutionResult:
    if runtime is not None:
        _append_failure_log(
            runtime.project,
            operation,
            asset_error_code,
            text,
            asset_id,
        )
    return fail_workflow_task(
        runtime,
        text=text,
        error_code=director_error_code,
        operation=operation,
        retryable=retryable,
    )


def _append_failure_log(
    project: ProjectState,
    operation: str,
    error_code: AssetProductionErrorCode,
    text: str,
    asset_id: str | None,
) -> None:
    try:
        append_project_log(
            project,
            ASSET_PRODUCTION_LOG,
            (
                f"{utc_now().isoformat()} "
                f"operation={operation} "
                f"status=failed "
                f"error_code={error_code.value} "
                f"asset_id={asset_id or 'none'} "
                f"message={text}\n"
            ),
        )
    except ProjectStorageError:
        return


def _persist_project_messages(project: ProjectState, messages: list) -> ProjectState:
    updated = project.model_copy(
        update={
            "messages": [*project.messages, *messages],
            "updated_at": utc_now(),
        }
    )
    write_project_state(updated)
    return updated


def _safe_error_text(error: Exception) -> str:
    text = str(error) or error.__class__.__name__
    return text[:1000]
