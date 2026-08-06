"""Application service for project brief creation and iteration."""

from collections.abc import Callable

from game_studio.config.project import MAX_BRIEF_REVISION_ATTEMPTS
from game_studio.domain.project import (
    BriefStatus,
    DirectorBriefResult,
    MessageSource,
    MessageType,
    ProjectDocumentPaths,
    ProjectListResult,
    ProjectOpenResult,
    ProjectRegistryEntry,
    ProjectState,
    ProjectStatus,
    ProjectWorkflowResult,
    UserMessage,
    WorkflowErrorCode,
    utc_now,
)
from game_studio.services.brief_markdown import render_project_brief
from game_studio.services.director import DirectorError, run_director
from game_studio.services.project_storage import (
    ProjectStorageError,
    create_unique_project_workspace,
    read_brief_markdown,
    read_project_state,
    read_registry_entries_lenient,
    upsert_registry_entry,
    write_brief_markdown,
    write_project_state,
)
from game_studio.validation.project import validate_feedback, validate_initial_request

DirectorCallable = Callable[
    [str, DirectorBriefResult | None, list[str], str | None], DirectorBriefResult
]


def start_project_brief(
    request: str,
    director: DirectorCallable | None = None,
) -> ProjectWorkflowResult:
    """Start a project brief from an initial game request."""
    validation = validate_initial_request(request)
    if not validation.valid:
        return _failure(
            validation.message or "Invalid request.", WorkflowErrorCode.VALIDATION_ERROR
        )

    project_id: str | None = None
    try:
        project_id, _ = create_unique_project_workspace()
        director_result = _call_director(
            director=director,
            original_request=request,
            current_result=None,
            previous_feedback=[],
            new_feedback=None,
        )
        now = utc_now()
        project = ProjectState(
            project_id=project_id,
            title=director_result.title,
            original_user_request=request.strip(),
            user_feedback=[],
            brief_status=director_result.status,
            project_status=_project_status_for_brief(director_result.status),
            current_director_result=director_result,
            document_paths=ProjectDocumentPaths(),
            revision_attempts=1,
            messages=[
                _message(MessageSource.SYSTEM, MessageType.INFO, "Project created."),
                _director_status_message(director_result),
            ],
            created_at=now,
            updated_at=now,
        )
        markdown = render_project_brief(director_result)
        _persist_project(project, markdown)
    except (DirectorError, ProjectStorageError, RuntimeError, ValueError) as error:
        return _failure(
            _safe_error_text(error),
            WorkflowErrorCode.DIRECTOR_ERROR
            if isinstance(error, (DirectorError, RuntimeError))
            else WorkflowErrorCode.STORAGE_ERROR,
        )

    return ProjectWorkflowResult(
        success=project.project_status is not ProjectStatus.FAILED,
        project=project,
        brief_markdown=markdown,
        messages=project.messages,
    )


def revise_project_brief(
    project_id: str,
    feedback: str,
    director: DirectorCallable | None = None,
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
        if project.revision_attempts >= MAX_BRIEF_REVISION_ATTEMPTS:
            return _failure(
                "Maximum project brief revision attempts reached.",
                WorkflowErrorCode.MAX_REVISIONS_REACHED,
                project=project,
            )
        director_result = _call_director(
            director=director,
            original_request=project.original_user_request,
            current_result=project.current_director_result,
            previous_feedback=project.user_feedback,
            new_feedback=feedback,
        )
        now = utc_now()
        messages = [
            *project.messages,
            _message(MessageSource.SYSTEM, MessageType.INFO, "Project brief updated."),
            _director_status_message(director_result),
        ]
        updated_project = project.model_copy(
            update={
                "title": director_result.title,
                "user_feedback": [*project.user_feedback, feedback.strip()],
                "brief_status": director_result.status,
                "project_status": _project_status_for_brief(director_result.status),
                "current_director_result": director_result,
                "revision_attempts": project.revision_attempts + 1,
                "messages": messages,
                "updated_at": now,
            }
        )
        markdown = render_project_brief(director_result)
        _persist_project(updated_project, markdown)
    except (DirectorError, ProjectStorageError, RuntimeError, ValueError) as error:
        return _failure(
            _safe_error_text(error),
            WorkflowErrorCode.DIRECTOR_ERROR
            if isinstance(error, (DirectorError, RuntimeError))
            else WorkflowErrorCode.STORAGE_ERROR,
        )

    return ProjectWorkflowResult(
        success=True,
        project=updated_project,
        brief_markdown=markdown,
        messages=updated_project.messages,
    )


def open_project(project_id: str) -> ProjectOpenResult:
    """Open a persisted project and its brief document."""
    try:
        project = read_project_state(project_id)
        markdown = read_brief_markdown(project)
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


def _call_director(
    *,
    director: DirectorCallable | None,
    original_request: str,
    current_result: DirectorBriefResult | None,
    previous_feedback: list[str],
    new_feedback: str | None,
) -> DirectorBriefResult:
    if director is not None:
        return director(
            original_request, current_result, previous_feedback, new_feedback
        )
    return run_director(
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
            status=project.project_status,
            directory_name=project.project_id,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
    )


def _project_status_for_brief(status: BriefStatus) -> ProjectStatus:
    if status is BriefStatus.ACCEPTED:
        return ProjectStatus.BRIEF_ACCEPTED
    if status is BriefStatus.REJECTED:
        return ProjectStatus.REJECTED
    return ProjectStatus.NEEDS_CLARIFICATION


def _director_status_message(result: DirectorBriefResult) -> UserMessage:
    if result.status is BriefStatus.ACCEPTED:
        return _message(
            MessageSource.DIRECTOR, MessageType.SUCCESS, "Project brief approved."
        )
    if result.status is BriefStatus.REJECTED:
        return _message(
            MessageSource.DIRECTOR, MessageType.WARNING, result.status_reason
        )
    return _message(MessageSource.DIRECTOR, MessageType.INFO, "Clarification required.")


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
    return UserMessage(source=source, type=type, text=text)


def _safe_error_text(error: Exception) -> str:
    if isinstance(error, RuntimeError) and "GOOGLE_API_KEY" in str(error):
        return "GOOGLE_API_KEY is not configured."
    return str(error) or error.__class__.__name__
