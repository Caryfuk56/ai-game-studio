from pathlib import Path

from game_studio.domain.production_plan import (
    PlanReviewFinding,
    PlanReviewSeverity,
    PlanReviewVerdict,
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanningErrorCode,
    ProductionPlanningStatus,
)
from game_studio.services import project_storage, project_workflow
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.git import GitCommandResult
from game_studio.services.production_planner import ProductionPlannerError
from game_studio.services.production_planning_workflow import (
    PRODUCTION_PLAN_COMMIT_MESSAGE,
    approve_production_plan,
    start_production_planning,
)
from tests.project_fixtures import (
    make_plan_review,
    make_production_plan,
    make_project_brief_creator_result,
)


def isolate_workflow(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)


def successful_git(command: tuple[str, ...] = ("git", "status")) -> GitCommandResult:
    return GitCommandResult(success=True, command=command, return_code=0)


def failed_git(stderr: str = "dirty") -> GitCommandResult:
    return GitCommandResult(
        success=False,
        command=("git", "status", "--porcelain"),
        return_code=0,
        stdout=" M file",
        stderr=stderr,
    )


def create_approved_project(monkeypatch, tmp_path):  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result()
        ),
        git_init=lambda path: successful_git(("git", "init")),
    )
    approved = project_workflow.approve_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: successful_git(("git", "commit")),
    )
    return approved.project


def test_approved_brief_creates_reviewed_draft_plan(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_approved_project(monkeypatch, tmp_path)
    registry = load_capability_registry()

    result = start_production_planning(
        project.project_id,  # type: ignore[union-attr]
        planner=lambda brief, capabilities, previous, review: make_production_plan(),
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=registry,
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
    )

    assert result.success is True
    assert result.status is ProductionPlanningStatus.WAITING_FOR_APPROVAL
    assert result.project is not None
    assert result.document is not None
    assert result.document.approval_status is ProductionPlanApprovalStatus.DRAFT
    plan_path = (
        Path(tmp_path)
        / result.project.directory_name
        / "studio"
        / ("production-plan.json")
    )
    assert plan_path.is_file()
    persisted = ProductionPlanDocument.model_validate_json(
        plan_path.read_text(encoding="utf-8")
    )
    assert persisted.plan.project.title == "Moon Orchard"


def test_unapproved_brief_blocks_before_planner_call(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result()
        ),
        git_init=lambda path: successful_git(("git", "init")),
    )
    called = False

    def planner(brief, capabilities, previous, review):  # noqa: ANN001
        nonlocal called
        called = True
        return make_production_plan()

    result = start_production_planning(
        first.project.project_id,  # type: ignore[union-attr]
        planner=planner,
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
    )

    assert result.success is False
    assert called is False
    assert result.error_code is ProductionPlanningErrorCode.PRECONDITION_FAILED


def test_dirty_git_blocks_before_planner_call(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_approved_project(monkeypatch, tmp_path)
    called = False

    def planner(brief, capabilities, previous, review):  # noqa: ANN001
        nonlocal called
        called = True
        return make_production_plan()

    result = start_production_planning(
        project.project_id,  # type: ignore[union-attr]
        planner=planner,
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: failed_git("dirty tree"),
    )

    assert result.success is False
    assert called is False
    assert result.error_code is ProductionPlanningErrorCode.GIT_ERROR
    log_path = (
        Path(tmp_path) / project.directory_name / "logs" / ("production-planning.log")
    )
    assert "dirty tree" in log_path.read_text(encoding="utf-8")


def test_human_approval_commits_after_draft(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_approved_project(monkeypatch, tmp_path)
    start = start_production_planning(
        project.project_id,  # type: ignore[union-attr]
        planner=lambda brief, capabilities, previous, review: make_production_plan(),
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
    )
    commits = []

    approved = approve_production_plan(
        start.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: (
            commits.append((path, message)) or successful_git(("git", "commit"))
        ),
    )

    assert approved.success is True
    assert approved.status is ProductionPlanningStatus.APPROVED
    assert commits == [
        (
            Path(tmp_path) / approved.project.directory_name,  # type: ignore[union-attr]
            PRODUCTION_PLAN_COMMIT_MESSAGE,
        )
    ]
    assert approved.document.approval_status is ProductionPlanApprovalStatus.APPROVED  # type: ignore[union-attr]


def test_review_loop_stops_at_configured_max(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_approved_project(monkeypatch, tmp_path)
    planner_calls = 0

    def planner(brief, capabilities, previous, review):  # noqa: ANN001
        nonlocal planner_calls
        planner_calls += 1
        return make_production_plan()

    def reviewer(brief, plan, capabilities):  # noqa: ANN001
        review = make_plan_review(PlanReviewVerdict.CHANGES_REQUESTED)
        return review.model_copy(
            update={
                "findings": [
                    PlanReviewFinding(
                        severity=PlanReviewSeverity.MAJOR,
                        message="Task ordering is incomplete.",
                    )
                ],
                "requested_changes": ["Fix task ordering."],
            }
        )

    result = start_production_planning(
        project.project_id,  # type: ignore[union-attr]
        planner=planner,
        reviewer=reviewer,
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
        max_review_iterations=2,
    )

    assert result.success is False
    assert planner_calls == 2
    assert result.error_code is ProductionPlanningErrorCode.MAX_REVISIONS_REACHED


def test_planner_failure_is_written_to_project_log(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_approved_project(monkeypatch, tmp_path)

    def planner(brief, capabilities, previous, review):  # noqa: ANN001
        raise ProductionPlannerError("Planner returned invalid structured output.")

    result = start_production_planning(
        project.project_id,  # type: ignore[union-attr]
        planner=planner,
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
    )

    log_path = (
        Path(tmp_path) / project.directory_name / "logs" / ("production-planning.log")
    )

    assert result.success is False
    assert result.error_code is ProductionPlanningErrorCode.PLANNER_ERROR
    assert "Planner returned invalid structured output." in log_path.read_text(
        encoding="utf-8"
    )
