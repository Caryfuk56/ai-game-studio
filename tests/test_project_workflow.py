from pathlib import Path

from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    ProjectStage,
)
from game_studio.services import project_storage, project_workflow
from game_studio.services.git import GitCommandResult
from tests.project_fixtures import make_project_brief_creator_result


def isolate_workflow(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)


def successful_git(command: tuple[str, ...] = ("git", "commit")) -> GitCommandResult:
    return GitCommandResult(success=True, command=command, return_code=0)


def failed_git() -> GitCommandResult:
    return GitCommandResult(
        success=False,
        command=("git", "commit"),
        return_code=1,
        stderr="commit failed",
    )


def test_valid_initial_request_creates_draft_project(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    git_paths: list[Path] = []

    result = project_workflow.start_project_brief(
        "Classic Two-Player Pong",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result()
        ),
        git_init=lambda path: git_paths.append(path) or successful_git(),
    )

    assert result.success is True
    assert result.project is not None
    assert result.project.current_stage is ProjectStage.BRIEF_DRAFT
    assert result.project.project_brief.analysis_status is BriefAnalysisStatus.ACCEPTED
    assert result.project.project_brief.approval_status is BriefApprovalStatus.DRAFT
    assert result.brief_markdown is not None
    assert (tmp_path / "projects.json").exists()
    assert git_paths == [tmp_path / "Classic_Two-Player_Pong"]
    assert result.project.title == "Classic Two-Player Pong"
    assert result.project.directory_name == "Classic_Two-Player_Pong"


def test_clarification_status_allows_feedback(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.NEEDS_CLARIFICATION)
        ),
        git_init=lambda path: successful_git(),
    )

    second = project_workflow.revise_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        "No timer, please.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(
                BriefAnalysisStatus.ACCEPTED,
                title="Moon Orchard Accepted",
            )
        ),
    )

    assert second.success is True
    assert second.project is not None
    assert second.project.current_stage is ProjectStage.BRIEF_DRAFT
    assert second.project.project_brief.analysis_status is BriefAnalysisStatus.ACCEPTED
    assert second.project.revision_attempts == 2
    assert second.project.user_feedback == ["No timer, please."]


def test_rejected_status_does_not_continue(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    result = project_workflow.start_project_brief(
        "Rejected Idea",
        "A vague non-game request that should be rejected by the brief creator.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.REJECTED)
        ),
        git_init=lambda path: successful_git(),
    )

    assert result.success is True
    assert result.project is not None
    assert result.project.current_stage is ProjectStage.REJECTED


def test_max_revision_count_prevents_creator_call(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.NEEDS_CLARIFICATION)
        ),
        git_init=lambda path: successful_git(),
    )
    project = first.project.model_copy(update={"revision_attempts": 3})  # type: ignore[union-attr]
    project_workflow.write_project_state(project)
    called = False

    def creator(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        return make_project_brief_creator_result()

    result = project_workflow.revise_project_brief(
        project.project_id,
        "More details.",
        creator=creator,
    )

    assert called is False
    assert result.success is False


def test_failed_write_does_not_return_success(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    def fail_write(project, markdown):  # noqa: ANN001
        raise project_workflow.ProjectStorageError("write failed")

    monkeypatch.setattr(project_workflow, "write_brief_markdown", fail_write)

    result = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result()
        ),
        git_init=lambda path: successful_git(),
    )

    assert result.success is False
    assert result.project is None


def test_approval_updates_metadata_and_runs_commit(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    commits = []
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )

    approved = project_workflow.approve_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: (
            commits.append((path, message)) or successful_git()
        ),
    )

    assert approved.success is True
    assert approved.project is not None
    assert approved.project.current_stage is ProjectStage.BRIEF_APPROVED
    assert (
        approved.project.project_brief.approval_status is BriefApprovalStatus.APPROVED
    )
    assert commits == [
        (
            tmp_path / approved.project.directory_name,
            "Approve Project Brief",
        )
    ]
    assert 'approval_status: "approved"' in (approved.brief_markdown or "")


def test_approval_requires_accepted_analysis(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.NEEDS_CLARIFICATION)
        ),
        git_init=lambda path: successful_git(),
    )

    approved = project_workflow.approve_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: successful_git(),
    )

    assert approved.success is False
    assert approved.error_code is project_workflow.WorkflowErrorCode.LIFECYCLE_ERROR


def test_approved_brief_cannot_be_revised(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )
    approved = project_workflow.approve_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: successful_git(),
    )
    called = False

    def creator(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        return make_project_brief_creator_result()

    revised = project_workflow.revise_project_brief(
        approved.project.project_id,  # type: ignore[union-attr]
        "Change the timer.",
        creator=creator,
    )

    assert called is False
    assert revised.success is False


def test_failed_approval_commit_restores_draft_metadata(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )

    approved = project_workflow.approve_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: failed_git(),
    )
    persisted = project_storage.read_project_state(first.project.project_id)  # type: ignore[union-attr]

    assert approved.success is False
    assert persisted.project_brief.approval_status is BriefApprovalStatus.DRAFT


def test_duplicate_project_directory_prevents_creation(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )
    called = False

    def creator(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        return make_project_brief_creator_result()

    second = project_workflow.start_project_brief(
        " Moon   Orchard ",
        "A different computer puzzle game with a clear goal and obstacle.",
        creator=creator,
        git_init=lambda path: successful_git(),
    )

    assert first.success is True
    assert second.success is False
    assert called is False


def test_git_failure_allows_retry_with_same_project_name(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: failed_git(),
    )

    second = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )

    assert first.success is False
    assert second.success is True
    assert second.project is not None
    assert (tmp_path / second.project.directory_name).is_dir()


def test_creator_failure_allows_same_name_retry(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    def failing_creator(original, current, previous, feedback):  # noqa: ANN001
        raise project_workflow.ProjectBriefCreatorError("temporary provider failure")

    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=failing_creator,
        git_init=lambda path: successful_git(),
    )

    second = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
        ),
        git_init=lambda path: successful_git(),
    )

    assert first.success is False
    assert second.success is True
