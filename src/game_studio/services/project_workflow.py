"""Application service for project brief creation and iteration."""

from collections.abc import Callable
from pathlib import Path

from game_studio.config.project import MAX_BRIEF_REVISION_ATTEMPTS
from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    MessageSource,
    MessageType,
    ProjectBriefCreatorResult,
    ProjectBriefDocumentState,
    ProjectListResult,
    ProjectOpenResult,
    ProjectRegistryEntry,
    ProjectStage,
    ProjectState,
    ProjectWorkflowResult,
    UserMessage,
    WorkflowErrorCode,
    utc_now,
)
from game_studio.services import messenger
from game_studio.services.brief_markdown import render_project_brief
from game_studio.services.git import GitCommandResult, commit_all, initialize_repository
from game_studio.services.project_brief_creator import (
    ProjectBriefCreatorError,
    run_project_brief_creator,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    create_named_project_workspace,
    delete_project_workspace,
    read_brief_markdown,
    read_production_plan_json,
    read_project_path,
    read_project_state,
    read_registry_entries_lenient,
    upsert_registry_entry,
    write_brief_markdown,
    write_project_state,
)
from game_studio.validation.project import (
    normalize_project_directory_name,
    validate_feedback,
    validate_initial_request,
    validate_project_name,
)

ProjectBriefCreatorCallable = Callable[
    [
        str,
        ProjectBriefCreatorResult | None,
        list[str],
        str | None,
    ],
    ProjectBriefCreatorResult,
]
GitInitializeCallable = Callable[[Path], GitCommandResult]
GitCommitCallable = Callable[[Path, str], GitCommandResult]


def start_project_brief(
    project_name: str,
    request: str,
    creator: ProjectBriefCreatorCallable | None = None,
    git_init: GitInitializeCallable | None = None,
) -> ProjectWorkflowResult:
    """Start a project brief from an initial game request."""
    name_validation = validate_project_name(project_name)
    if not name_validation.valid:
        return _failure(
            name_validation.message or "Invalid project name.",
            WorkflowErrorCode.VALIDATION_ERROR,
        )
    validation = validate_initial_request(request)
    if not validation.valid:
        return _failure(
            validation.message or "Invalid request.", WorkflowErrorCode.VALIDATION_ERROR
        )

    created_directory_name: str | None = None
    try:
        display_title = project_name.strip()
        directory_name = normalize_project_directory_name(project_name)
        project_id, project_path = create_named_project_workspace(
            directory_name,
            display_title,
        )
        created_directory_name = directory_name
        project = _new_draft_project(project_id, display_title, directory_name, request)
        write_project_state(project)
        write_brief_markdown(project, "# Project Brief\n\nPending generation.\n")
        git_result = (git_init or initialize_repository)(project_path)
        if not git_result.success:
            cleanup_error = _cleanup_failed_creation(created_directory_name)
            return _failure(
                _with_cleanup_error(_git_error_text(git_result), cleanup_error),
                WorkflowErrorCode.GIT_ERROR,
            )

        creator_result = _call_project_brief_creator(
            creator=creator,
            original_request=request,
            current_result=None,
            previous_feedback=[],
            new_feedback=None,
        )
        now = utc_now()
        updated_project = project.model_copy(
            update={
                "current_stage": _project_stage_for_analysis(creator_result.status),
                "project_brief": project.project_brief.model_copy(
                    update={
                        "analysis_status": creator_result.status,
                        "updated_at": now,
                    }
                ),
                "current_project_brief_result": creator_result,
                "revision_attempts": 1,
                "messages": [
                    *project.messages,
                    _project_brief_creator_status_message(creator_result),
                ],
                "updated_at": now,
            }
        )
        markdown = render_project_brief(updated_project)
        _persist_project(updated_project, markdown)
    except (
        ProjectBriefCreatorError,
        ProjectStorageError,
        RuntimeError,
        ValueError,
    ) as error:
        cleanup_error = _cleanup_failed_creation(created_directory_name)
        return _failure(
            _with_cleanup_error(_safe_error_text(error), cleanup_error),
            WorkflowErrorCode.PROJECT_BRIEF_CREATOR_ERROR
            if isinstance(error, (ProjectBriefCreatorError, RuntimeError))
            else WorkflowErrorCode.STORAGE_ERROR,
        )

    return ProjectWorkflowResult(
        success=updated_project.current_stage is not ProjectStage.FAILED,
        project=updated_project,
        brief_markdown=markdown,
        messages=updated_project.messages,
    )


def revise_project_brief(
    project_id: str,
    feedback: str,
    creator: ProjectBriefCreatorCallable | None = None,
) -> ProjectWorkflowResult:
    """Revise an existing project brief using user feedback."""
    validation = validate_feedback(feedback)
    if not validation.valid:
        return _failure(
            validation.message or "Invalid feedback.",
            WorkflowErrorCode.VALIDATION_ERROR,
        )

    try:
        project = read_project_state(project_id)
        if project.project_brief.approval_status is BriefApprovalStatus.APPROVED:
            return _failure(
                "Approved Project Briefs cannot be revised in this milestone.",
                WorkflowErrorCode.LIFECYCLE_ERROR,
                project=project,
            )
        if project.revision_attempts >= MAX_BRIEF_REVISION_ATTEMPTS:
            return _failure(
                "Maximum project brief revision attempts reached.",
                WorkflowErrorCode.MAX_REVISIONS_REACHED,
                project=project,
            )
        creator_result = _call_project_brief_creator(
            creator=creator,
            original_request=project.original_user_request,
            current_result=project.current_project_brief_result,
            previous_feedback=project.user_feedback,
            new_feedback=feedback,
        )
        now = utc_now()
        messages = [
            *project.messages,
            _message(MessageSource.SYSTEM, MessageType.INFO, "Project brief updated."),
            _project_brief_creator_status_message(creator_result),
        ]
        updated_project = project.model_copy(
            update={
                "user_feedback": [*project.user_feedback, feedback.strip()],
                "current_stage": _project_stage_for_analysis(creator_result.status),
                "project_brief": project.project_brief.model_copy(
                    update={
                        "analysis_status": creator_result.status,
                        "updated_at": now,
                    }
                ),
                "current_project_brief_result": creator_result,
                "revision_attempts": project.revision_attempts + 1,
                "messages": messages,
                "updated_at": now,
            }
        )
        markdown = render_project_brief(updated_project)
        _persist_project(updated_project, markdown)
    except (
        ProjectBriefCreatorError,
        ProjectStorageError,
        RuntimeError,
        ValueError,
    ) as error:
        return _failure(
            _safe_error_text(error),
            WorkflowErrorCode.PROJECT_BRIEF_CREATOR_ERROR
            if isinstance(error, (ProjectBriefCreatorError, RuntimeError))
            else WorkflowErrorCode.STORAGE_ERROR,
        )

    return ProjectWorkflowResult(
        success=True,
        project=updated_project,
        brief_markdown=markdown,
        messages=updated_project.messages,
    )


def approve_project_brief(
    project_id: str,
    git_commit: GitCommitCallable | None = None,
) -> ProjectWorkflowResult:
    """Approve a draft Project Brief and commit the approved document."""
    try:
        project = read_project_state(project_id)
        if project.project_brief.analysis_status is not BriefAnalysisStatus.ACCEPTED:
            return _failure(
                "Only Project Briefs with accepted analysis can be approved.",
                WorkflowErrorCode.LIFECYCLE_ERROR,
                project=project,
            )
        if project.project_brief.approval_status is BriefApprovalStatus.APPROVED:
            markdown = read_brief_markdown(project)
            return ProjectWorkflowResult(
                success=True,
                project=project,
                brief_markdown=markdown,
                messages=[
                    _message(
                        MessageSource.SYSTEM,
                        MessageType.INFO,
                        "Project Brief is already approved.",
                    )
                ],
            )
        now = utc_now()
        approved_project = project.model_copy(
            update={
                "current_stage": ProjectStage.BRIEF_APPROVED,
                "project_brief": project.project_brief.model_copy(
                    update={
                        "approval_status": BriefApprovalStatus.APPROVED,
                        "updated_at": now,
                        "approved_at": now,
                    }
                ),
                "messages": [
                    *project.messages,
                    _message(
                        MessageSource.SYSTEM,
                        MessageType.SUCCESS,
                        "Project Brief approved.",
                    ),
                ],
                "updated_at": now,
            }
        )
        markdown = render_project_brief(approved_project)
        _persist_project(approved_project, markdown)
        project_path = read_project_path(approved_project)
        git_result = (git_commit or commit_all)(
            project_path,
            "Approve Project Brief",
        )
        if not git_result.success:
            _persist_project(project, render_project_brief(project))
            return _failure(
                _git_error_text(git_result),
                WorkflowErrorCode.GIT_ERROR,
                project=project,
            )
    except (ProjectStorageError, RuntimeError, ValueError) as error:
        return _failure(_safe_error_text(error), WorkflowErrorCode.STORAGE_ERROR)

    return ProjectWorkflowResult(
        success=True,
        project=approved_project,
        brief_markdown=markdown,
        messages=approved_project.messages,
    )


def open_project(project_id: str) -> ProjectOpenResult:
    """Open a persisted project and its brief document."""
    try:
        project = read_project_state(project_id)
        markdown = read_brief_markdown(project)
        production_plan_json = (
            read_production_plan_json(project)
            if project.production_plan is not None
            else None
        )
    except (ProjectStorageError, ValueError) as error:
        message = _message(
            MessageSource.SYSTEM, MessageType.ERROR, _safe_error_text(error)
        )
        return ProjectOpenResult(
            success=False,
            messages=[message],
            error_code=WorkflowErrorCode.NOT_FOUND,
        )
    return ProjectOpenResult(
        success=True,
        project=project,
        brief_markdown=markdown,
        production_plan_json=production_plan_json,
        messages=project.messages,
    )


def list_projects() -> ProjectListResult:
    """List projects from the registry."""
    entries, issues = read_registry_entries_lenient()
    messages = [
        _message(MessageSource.SYSTEM, MessageType.WARNING, issue.message)
        for issue in issues
    ]
    return ProjectListResult(entries=entries, issues=issues, messages=messages)


def _call_project_brief_creator(
    *,
    creator: ProjectBriefCreatorCallable | None,
    original_request: str,
    current_result: ProjectBriefCreatorResult | None,
    previous_feedback: list[str],
    new_feedback: str | None,
) -> ProjectBriefCreatorResult:
    if creator is not None:
        return creator(
            original_request, current_result, previous_feedback, new_feedback
        )
    return run_project_brief_creator(
        original_request=original_request,
        current_result=current_result,
        previous_feedback=previous_feedback,
        new_feedback=new_feedback,
    )


def _persist_project(project: ProjectState, markdown: str) -> None:
    write_brief_markdown(project, markdown)
    write_project_state(project)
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


def _new_draft_project(
    project_id: str,
    display_title: str,
    directory_name: str,
    request: str,
) -> ProjectState:
    now = utc_now()
    return ProjectState(
        project_id=project_id,
        title=display_title,
        directory_name=directory_name,
        original_user_request=request.strip(),
        user_feedback=[],
        current_stage=ProjectStage.BRIEF_DRAFT,
        project_brief=ProjectBriefDocumentState(
            analysis_status=BriefAnalysisStatus.NEEDS_CLARIFICATION,
            created_at=now,
            updated_at=now,
        ),
        current_project_brief_result=None,
        revision_attempts=0,
        messages=[
            _message(MessageSource.SYSTEM, MessageType.INFO, "Project created."),
        ],
        created_at=now,
        updated_at=now,
    )


def _project_stage_for_analysis(status: BriefAnalysisStatus) -> ProjectStage:
    if status is BriefAnalysisStatus.REJECTED:
        return ProjectStage.REJECTED
    return ProjectStage.BRIEF_DRAFT


def _project_brief_creator_status_message(
    result: ProjectBriefCreatorResult,
) -> UserMessage:
    if result.status is BriefAnalysisStatus.ACCEPTED:
        return _message(
            MessageSource.PROJECT_BRIEF_CREATOR,
            MessageType.SUCCESS,
            "Project Brief is ready for review.",
        )
    if result.status is BriefAnalysisStatus.REJECTED:
        return _message(
            MessageSource.PROJECT_BRIEF_CREATOR,
            MessageType.WARNING,
            result.status_reason,
        )
    return _message(
        MessageSource.PROJECT_BRIEF_CREATOR,
        MessageType.INFO,
        "Clarification required.",
    )


def _failure(
    text: str,
    error_code: WorkflowErrorCode,
    project: ProjectState | None = None,
) -> ProjectWorkflowResult:
    message = _message(MessageSource.SYSTEM, MessageType.ERROR, text)
    return ProjectWorkflowResult(
        success=False,
        project=project,
        messages=[message],
        error_code=error_code,
    )


def _message(source: MessageSource, type: MessageType, text: str) -> UserMessage:
    return messenger.message(source, type, text)


def _safe_error_text(error: Exception) -> str:
    if isinstance(error, RuntimeError) and "GOOGLE_API_KEY" in str(error):
        return "GOOGLE_API_KEY is not configured."
    return str(error) or error.__class__.__name__


def _cleanup_failed_creation(directory_name: str | None) -> str | None:
    if directory_name is None:
        return None
    try:
        delete_project_workspace(directory_name)
    except ProjectStorageError as error:
        return str(error)
    return None


def _with_cleanup_error(text: str, cleanup_error: str | None) -> str:
    if cleanup_error is None:
        return text
    return f"{text} Cleanup also failed: {cleanup_error}"


def _git_error_text(result: GitCommandResult) -> str:
    detail = result.stderr.strip() or result.stdout.strip() or "Git command failed."
    return f"Git failed while running {' '.join(result.command)}: {detail}"
