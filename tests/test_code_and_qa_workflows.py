import json
from pathlib import Path

from game_studio.domain.director import (
    ContextSummary,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskSpec,
)
from game_studio.domain.production_plan import (
    PlanReviewResult,
    PlanReviewVerdict,
    ProductionMilestone,
    ProductionPlan,
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanProject,
    ProductionPlanReviewStatus,
    ProductionTask,
    ProductionTaskStatus,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.code_workflow import start_code_workflow
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
)
from game_studio.services.project_storage import (
    read_project_document,
    repository_file_exists,
    write_production_plan_json,
    write_project_document,
)
from game_studio.services.qa_workflow import start_qa_workflow
from game_studio.services.work_task_dispatch import execute_active_work_task
from tests.test_director_service import create_production_ready_project


def make_workflow_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a deterministic playable test game.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Playable test build",
                description="Generated game scaffold and QA outputs exist.",
                acceptance_criteria=["QA outputs are produced."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Prepare implementation tasks",
                description="Create implementation-tasks.json.",
                recommended_capabilities=["task_planner"],
                required_inputs=["project-brief.md"],
                outputs=["implementation-tasks.json"],
                acceptance_criteria=["Implementation tasks exist."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Build test game",
                description="Create deterministic repository files.",
                recommended_capabilities=["code_workflow"],
                required_inputs=["implementation-tasks.json"],
                outputs=["playable-game-build.md"],
                acceptance_criteria=["repository/index.html exists."],
                blocked_by=["T01"],
                blocks=["T03"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T03",
                name="Run deterministic QA",
                description="Check generated repository files.",
                recommended_capabilities=["qa_workflow"],
                required_inputs=["playable-game-build.md", "implementation-tasks.json"],
                outputs=["qa-results.json", "qa-artifacts.md"],
                acceptance_criteria=["qa-results.json reports passed."],
                blocked_by=["T02"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[],
    )


def prepare_code_workflow_project(monkeypatch, tmp_path):  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_workflow_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    write_production_plan_json(project, document.model_dump_json(indent=2))
    write_project_document(project, "studio/game-design.md", "# Game Design\n")
    write_project_document(
        project,
        "studio/implementation-tasks.json",
        json.dumps({"tasks": [{"id": "C01", "title": "Build test game"}]}),
    )
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=document.version,
            workflow_status=DirectorWorkflowStatus.IDLE,
            task_statuses={
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.READY,
                "T03": RuntimeTaskStatus.PENDING,
            },
        ),
    )
    started = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: ContextSummary(
            concise_summary="Run workflow.",
            preserved_requirements=["Use deterministic scaffold."],
            preserved_constraints=[],
            referenced_artifacts=task.required_inputs,
            warnings=[],
        ),
        task_writer=_fake_work_task,
    )
    assert started.success is True
    return started.project


def _fake_work_task(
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
        goal="Execute workflow capability.",
        summary=summary.concise_summary,
        instructions=["Run the assigned workflow."],
        required_inputs=task.required_inputs,
        expected_outputs=task.outputs,
        acceptance_criteria=task.acceptance_criteria,
        constraints=["Use trusted deterministic code only."],
        estimated_complexity="small",
        estimated_effort=2,
        warnings=[],
    )


def test_code_workflow_creates_repository_files_and_continues(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_code_workflow_project(monkeypatch, tmp_path)

    result = start_code_workflow(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        director_runner=lambda project_id: start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: ContextSummary(
                concise_summary="Run QA.",
                preserved_requirements=[],
                preserved_constraints=[],
                referenced_artifacts=task.required_inputs,
                warnings=[],
            ),
            task_writer=_fake_work_task,
        ),
    )

    project_path = Path(tmp_path) / project.directory_name
    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is True
    assert (project_path / "repository" / "index.html").is_file()
    assert (project_path / "repository" / "game.js").is_file()
    assert (project_path / "studio" / "playable-game-build.md").is_file()
    assert registry.tasks[0].status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[0].output_files == [
        "playable-game-build.md",
        "repository/index.html",
        "repository/style.css",
        "repository/game.js",
        "repository/README.md",
    ]
    assert registry.tasks[1].assigned_capability == "qa_workflow"
    assert state is not None
    assert state.active_work_task_id == "WT-002"


def test_code_workflow_fails_when_required_input_is_missing(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_code_workflow_project(monkeypatch, tmp_path)
    implementation_tasks = (
        Path(tmp_path) / project.directory_name / "studio" / "implementation-tasks.json"
    )
    implementation_tasks.unlink()

    result = start_code_workflow(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
            messages=[],
        ),
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is False
    assert "Required input is missing: implementation-tasks.json" in (
        result.messages[0].text
    )
    assert registry.tasks[0].status is RuntimeTaskStatus.FAILED
    assert state is not None
    assert state.task_statuses["T02"] is RuntimeTaskStatus.FAILED
    assert not repository_file_exists(project, "index.html")


def test_qa_workflow_persists_results(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = prepare_code_workflow_project(monkeypatch, tmp_path)
    first = start_code_workflow(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        director_runner=lambda project_id: start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: ContextSummary(
                concise_summary="Run QA.",
                preserved_requirements=[],
                preserved_constraints=[],
                referenced_artifacts=task.required_inputs,
                warnings=[],
            ),
            task_writer=_fake_work_task,
        ),
    )
    assert first.success is True

    result = start_qa_workflow(
        project.project_id,
        "WT-002",
        capability_registry=load_capability_registry(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    qa_results = read_project_document(project, "studio/qa-results.json")
    assert result.success is True
    assert registry.tasks[1].status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[1].output_files == ["qa-results.json", "qa-artifacts.md"]
    assert state is not None
    assert state.task_statuses["T03"] is RuntimeTaskStatus.COMPLETED
    assert '"status": "passed"' in qa_results


def test_dispatch_executes_code_and_qa_workflows(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = prepare_code_workflow_project(monkeypatch, tmp_path)
    code_calls = []

    def fake_code_workflow(project_id, work_task_id, **kwargs):  # noqa: ANN001
        code_calls.append((project_id, work_task_id, kwargs["capability_registry"]))
        return DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
            messages=[],
        )

    monkeypatch.setattr(
        "game_studio.services.work_task_dispatch.start_code_workflow",
        fake_code_workflow,
    )

    code_result = execute_active_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
    )

    assert code_result.success is True
    assert code_calls[0][1] == "WT-001"

    start_code_workflow(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        director_runner=lambda project_id: start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: ContextSummary(
                concise_summary="Run QA.",
                preserved_requirements=[],
                preserved_constraints=[],
                referenced_artifacts=task.required_inputs,
                warnings=[],
            ),
            task_writer=_fake_work_task,
        ),
    )
    qa_calls = []

    def fake_qa_workflow(project_id, work_task_id, **kwargs):  # noqa: ANN001
        qa_calls.append((project_id, work_task_id, kwargs["capability_registry"]))
        return DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
            messages=[],
        )

    monkeypatch.setattr(
        "game_studio.services.work_task_dispatch.start_qa_workflow",
        fake_qa_workflow,
    )

    qa_result = execute_active_work_task(
        project.project_id,
        "WT-002",
        capability_registry=load_capability_registry(),
    )

    assert qa_result.success is True
    assert qa_calls[0][1] == "WT-002"
