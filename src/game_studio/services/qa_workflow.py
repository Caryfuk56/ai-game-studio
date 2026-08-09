"""Initial deterministic QA workflow for generated test games."""

import json

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.director import (
    DirectorErrorCode,
    WorkTaskExecutionResult,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.domain.project import utc_now
from game_studio.services import messenger
from game_studio.services.project_storage import (
    ProjectStorageError,
    project_document_exists,
    repository_file_exists,
    write_project_document,
)
from game_studio.services.workflow_task_runtime import (
    DirectorRunnerCallable,
    WorkflowTaskRuntime,
    WorkflowTaskRuntimeError,
    complete_workflow_task,
    fail_workflow_task,
    load_active_workflow_task,
    mark_workflow_task_in_progress,
)


class QaWorkflowError(RuntimeError):
    """Raised when deterministic QA checks fail."""


def start_qa_workflow(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Run deterministic file-existence QA for the generated test game."""
    runtime: WorkflowTaskRuntime | None = None
    try:
        runtime = load_active_workflow_task(
            project_id,
            work_task_id,
            "qa_workflow",
            capability_registry=capability_registry,
        )
        runtime = mark_workflow_task_in_progress(runtime)
        checks = _run_checks(runtime)
        success = all(check["passed"] for check in checks)
        results = {
            "document_type": "qa_results",
            "version": 1,
            "project_id": runtime.project.project_id,
            "work_task_id": runtime.work_task.id,
            "status": "passed" if success else "failed",
            "checks": checks,
            "created_at": utc_now().isoformat(),
        }
        write_project_document(
            runtime.project,
            "studio/qa-results.json",
            json.dumps(results, indent=2),
        )
        write_project_document(
            runtime.project,
            "studio/qa-artifacts.md",
            _render_qa_artifacts(results),
        )
        if not success:
            raise QaWorkflowError("Deterministic QA checks failed.")
        messages = [
            messenger.progress(f"Starting qa_workflow for {runtime.work_task.id}."),
            messenger.success("QA checks passed and qa-results.json was created."),
        ]
        return complete_workflow_task(
            runtime,
            output_files=["qa-results.json", "qa-artifacts.md"],
            messages=messages,
            model_selection=model_selection,
            director_runner=director_runner,
            diary_entry=f"- {runtime.work_task.id} completed deterministic QA.",
        )
    except (ProjectStorageError, WorkflowTaskRuntimeError, QaWorkflowError) as error:
        return fail_workflow_task(
            runtime,
            text=_safe_error_text(error),
            error_code=DirectorErrorCode.CAPABILITY_ERROR,
            operation="start_qa_workflow",
            retryable=False,
        )


def _run_checks(runtime: WorkflowTaskRuntime) -> list[dict[str, object]]:
    checks = [
        {
            "name": "repository/index.html exists",
            "passed": repository_file_exists(runtime.project, "index.html"),
        },
        {
            "name": "repository/game.js exists",
            "passed": repository_file_exists(runtime.project, "game.js"),
        },
        {
            "name": "repository/style.css exists",
            "passed": repository_file_exists(runtime.project, "style.css"),
        },
        {
            "name": "studio/playable-game-build.md exists",
            "passed": project_document_exists(
                runtime.project,
                "studio/playable-game-build.md",
            ),
        },
    ]
    return checks


def _render_qa_artifacts(results: dict[str, object]) -> str:
    checks = results["checks"]
    lines = ["# QA Artifacts", "", f"Status: {results['status']}", ""]
    for check in checks:  # type: ignore[assignment]
        marker = "PASS" if check["passed"] else "FAIL"
        lines.append(f"- {marker}: {check['name']}")
    lines.append("")
    return "\n".join(lines)


def _safe_error_text(error: Exception) -> str:
    text = str(error) or error.__class__.__name__
    return text[:1000]
