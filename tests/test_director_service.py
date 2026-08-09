from pathlib import Path

from game_studio.domain.director import (
    ContextSummary,
    DirectorErrorCode,
    DirectorWorkflowStatus,
    RuntimeTaskStatus,
    WorkTaskSpec,
)
from game_studio.domain.production_plan import (
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanReviewStatus,
    ProductionTask,
)
from game_studio.services import project_storage, project_workflow
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import (
    collect_selected_context,
    describe_no_executable_task_reason,
    find_executable_tasks,
    initialize_execution_state,
    resolve_execution_capability,
    select_next_task,
    start_director_cycle,
)
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
)
from game_studio.services.git import GitCommandResult
from game_studio.services.production_planning_workflow import (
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


def create_production_ready_project(monkeypatch, tmp_path):  # noqa: ANN001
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
    planned = start_production_planning(
        approved.project.project_id,  # type: ignore[union-attr]
        planner=lambda brief, capabilities, previous, review: make_production_plan(),
        reviewer=lambda brief, plan, capabilities: make_plan_review(),
        capability_registry=load_capability_registry(),
        git_repository_check=lambda path: successful_git(("git", "rev-parse")),
        git_clean_check=lambda path: successful_git(("git", "status")),
    )
    approved_plan = approve_production_plan(
        planned.project.project_id,  # type: ignore[union-attr]
        git_commit=lambda path, message: successful_git(("git", "commit")),
    )
    return approved_plan.project


def make_document(capability: str = "game_designer") -> ProductionPlanDocument:
    return ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_production_plan(capability),
        review=make_plan_review(),
    )


def make_summary() -> ContextSummary:
    return ContextSummary(
        concise_summary="Define the game using approved context.",
        preserved_requirements=["Grid puzzles"],
        preserved_constraints=["Weekend MVP scope"],
        referenced_artifacts=["project-brief.md"],
        warnings=[],
    )


def fake_work_task(
    work_task_id: str,
    task: ProductionTask,
    summary: ContextSummary,
    capability,
) -> WorkTaskSpec:  # noqa: ANN001
    return WorkTaskSpec(
        id=work_task_id,
        title=task.name,
        source_task_id=task.id,
        assigned_capability=capability.name,
        goal="Create the selected production artifact.",
        summary=summary.concise_summary,
        instructions=["Complete the selected production task."],
        required_inputs=task.required_inputs,
        expected_outputs=task.outputs,
        acceptance_criteria=task.acceptance_criteria,
        constraints=["Remain within approved MVP scope."],
        estimated_complexity="small",
        estimated_effort=3,
        warnings=[],
    )


def test_start_director_cycle_persists_one_work_task_and_keeps_plan_immutable(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    project_path = Path(tmp_path) / project.directory_name
    plan_path = project_path / "studio" / "production-plan.json"
    before_plan = plan_path.read_text(encoding="utf-8")

    result = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )

    assert result.success is True
    assert result.status is DirectorWorkflowStatus.WAITING_FOR_WORK
    assert result.work_task is not None
    assert result.work_task.id == "WT-001"
    assert result.work_task.assigned_capability == "game_designer"
    assert plan_path.read_text(encoding="utf-8") == before_plan
    assert (project_path / "studio" / "execution-state.json").is_file()
    assert (project_path / "studio" / "work-tasks.json").is_file()
    work_task_path = (
        project_path / "studio" / "work-tasks" / "WT-001-define-core-gameplay.json"
    )
    assert work_task_path.is_file()
    assert '"id": "WT-001"' in work_task_path.read_text(encoding="utf-8")
    diary = (project_path / "studio" / "implementation-diary.md").read_text(
        encoding="utf-8"
    )
    assert "Prepared WT-001 for game_designer" in diary
    state = read_execution_state(result.project)  # type: ignore[arg-type]
    assert state is not None
    assert state.task_statuses["T01"] is RuntimeTaskStatus.IN_PROGRESS
    assert state.active_work_task_id == "WT-001"


def test_second_director_cycle_does_not_create_duplicate_work_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    first = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )

    second = start_director_cycle(
        first.project.project_id,  # type: ignore[union-attr]
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )

    registry = read_work_task_registry(second.project)  # type: ignore[arg-type]
    assert second.success is True
    assert len(registry.tasks) == 1
    assert "already active" in second.messages[0].text


def test_executable_task_detection_requires_completed_dependencies(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = make_document()
    state = initialize_execution_state(project, document)
    registry = read_work_task_registry(project)

    executable = find_executable_tasks(
        document=document,
        execution_state=state,
        work_registry=registry,
        project=project,
        capability_registry=load_capability_registry(),
    )

    assert [task.id for task in executable] == ["T01"]

    completed_state = state.model_copy(
        update={
            "task_statuses": {
                **state.task_statuses,
                "T01": RuntimeTaskStatus.COMPLETED,
            }
        }
    )
    (Path(tmp_path) / project.directory_name / "studio" / "game-design.md").write_text(
        "# Game Design\n",
        encoding="utf-8",
    )
    executable_after_dependency = find_executable_tasks(
        document=document,
        execution_state=completed_state,
        work_registry=registry,
        project=project,
        capability_registry=load_capability_registry(),
    )

    assert [task.id for task in executable_after_dependency] == ["T02"]


def test_required_input_missing_blocks_task(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = make_document()
    state = initialize_execution_state(project, document).model_copy(
        update={
            "task_statuses": {
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.PENDING,
            }
        }
    )

    executable = find_executable_tasks(
        document=document,
        execution_state=state,
        work_registry=read_work_task_registry(project),
        project=project,
        capability_registry=load_capability_registry(),
    )

    assert executable == []


def test_no_executable_task_reason_names_missing_artifact(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = make_document()
    state = initialize_execution_state(project, document).model_copy(
        update={
            "task_statuses": {
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.PENDING,
            }
        }
    )

    reason = describe_no_executable_task_reason(
        document=document,
        execution_state=state,
        work_registry=read_work_task_registry(project),
        project=project,
        capability_registry=load_capability_registry(),
    )

    assert "T02 waits for artifacts: game-design.md" in reason


def test_capability_resolution_ignores_tools() -> None:
    registry = load_capability_registry()
    task = make_production_plan("git").tasks[0]

    assert resolve_execution_capability(task, registry) is None


def test_unknown_capability_is_not_executable(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = make_document("game_designer")
    task = document.plan.tasks[0].model_copy(
        update={"recommended_capabilities": ["imaginary_agent"]}
    )
    document = document.model_copy(
        update={"plan": document.plan.model_copy(update={"tasks": [task]})}
    )
    state = initialize_execution_state(project, document)

    executable = find_executable_tasks(
        document=document,
        execution_state=state,
        work_registry=read_work_task_registry(project),
        project=project,
        capability_registry=load_capability_registry(),
    )

    assert executable == []


def test_selection_preserves_plan_order() -> None:
    plan = make_production_plan()
    tasks = [plan.tasks[1], plan.tasks[0]]

    assert select_next_task(tasks).id == "T02"  # type: ignore[union-attr]


def test_context_selection_loads_only_required_artifacts(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    task = make_production_plan().tasks[0]
    capability = load_capability_registry().require("game_designer")
    project_path = Path(tmp_path) / project.directory_name
    (project_path / "studio" / "unrelated.md").write_text(
        "ignore me",
        encoding="utf-8",
    )

    selected = collect_selected_context(project, task, capability)

    assert [artifact.name for artifact in selected.artifacts] == ["project-brief.md"]
    assert "unrelated" not in selected.model_dump_json()


def test_start_director_cycle_logs_task_writer_failure(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)

    def failing_writer(work_task_id, task, summary, capability):  # noqa: ANN001
        raise RuntimeError("boom")

    result = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=failing_writer,
    )

    log_path = Path(tmp_path) / project.directory_name / "logs" / "director.log"
    assert result.success is False
    assert result.error_code is DirectorErrorCode.TASK_WRITER_ERROR
    assert "boom" in log_path.read_text(encoding="utf-8")


def test_start_director_cycle_reports_unexpected_failure_as_internal_error(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)

    def failing_summarizer(selected, task):  # noqa: ANN001
        raise RuntimeError("unexpected")

    result = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=failing_summarizer,
        task_writer=fake_work_task,
    )

    log_path = Path(tmp_path) / project.directory_name / "logs" / "director.log"
    assert result.success is False
    assert result.error_code is DirectorErrorCode.INTERNAL_ERROR
    assert "unexpected" in log_path.read_text(encoding="utf-8")


def test_invalid_existing_execution_state_is_not_treated_as_missing(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    state_path = (
        Path(tmp_path) / project.directory_name / "studio" / "execution-state.json"
    )
    state_path.write_text("{not valid json", encoding="utf-8")

    result = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )

    assert result.success is False
    assert result.error_code is DirectorErrorCode.STORAGE_ERROR
    assert not (
        Path(tmp_path)
        / project.directory_name
        / "studio"
        / "work-tasks"
        / "WT-001-define-core-gameplay.json"
    ).exists()


def test_precondition_blocks_unapproved_project(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "Moon Orchard",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=lambda original, current, previous, feedback: (
            make_project_brief_creator_result()
        ),
        git_init=lambda path: successful_git(("git", "init")),
    )

    result = start_director_cycle(first.project.project_id)  # type: ignore[union-attr]

    assert result.success is False
    assert result.error_code is DirectorErrorCode.PRECONDITION_FAILED
