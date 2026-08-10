from game_studio.domain.director import RuntimeTaskStatus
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
from game_studio.services.director import (
    collect_selected_context,
    find_executable_tasks,
    initialize_execution_state,
)
from game_studio.services.director_storage import read_work_task_registry
from game_studio.services.project_storage import (
    write_project_binary,
    write_project_document,
)
from game_studio.validation.production_plan import add_asset_production_workflow_task
from tests.test_director_service import create_production_ready_project
from tests.test_production_plan_models import make_visual_reference_to_code_plan


def make_binary_artifact_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Use a visual reference before implementation planning.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Implementation planning ready",
                description="Visual reference has been created.",
                acceptance_criteria=["Implementation planning can start."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Create visual reference",
                description="Create a generated visual reference.",
                recommended_capabilities=["visual_reference_workflow"],
                required_inputs=["project-brief.md"],
                outputs=["visual-reference.png", "visual-reference.json"],
                acceptance_criteria=["Visual reference exists."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Prepare implementation tasks",
                description="Create implementation tasks from design context.",
                recommended_capabilities=["task_planner"],
                required_inputs=["visual-reference.png", "visual-reference.json"],
                outputs=["implementation-tasks.json"],
                acceptance_criteria=["Implementation tasks exist."],
                blocked_by=["T01"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[],
    )


def test_director_schedules_task_with_binary_required_input(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_binary_artifact_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    state = initialize_execution_state(project, document).model_copy(
        update={
            "task_statuses": {
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.PENDING,
            }
        }
    )
    write_project_binary(project, "studio/visual-reference.png", b"\x89PNG\r\n")
    write_project_document(project, "studio/visual-reference.json", "{}")

    executable = find_executable_tasks(
        document=document,
        execution_state=state,
        work_registry=read_work_task_registry(project),
        project=project,
        capability_registry=load_capability_registry(),
    )
    context = collect_selected_context(
        project,
        executable[0],
        load_capability_registry().require("task_planner"),
    )

    assert [task.id for task in executable] == ["T02"]
    assert context.artifacts[0].name == "visual-reference.png"
    assert context.artifacts[0].content == (
        "visual-reference.png exists at studio/visual-reference.png."
    )


def test_director_schedules_asset_production_when_visual_reference_not_written(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    registry = load_capability_registry()
    plan = add_asset_production_workflow_task(
        make_visual_reference_to_code_plan(),
        registry,
    )
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=plan,
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    state = initialize_execution_state(project, document).model_copy(
        update={
            "task_statuses": {
                task.id: (
                    RuntimeTaskStatus.COMPLETED
                    if task.id in {"T01", "T02", "T03", "T04"}
                    else RuntimeTaskStatus.PENDING
                )
                for task in plan.tasks
            }
        }
    )
    write_project_document(project, "studio/game-design.md", "# Game Design")
    write_project_document(project, "studio/visual-design.md", "# Visual Design")

    executable = find_executable_tasks(
        document=document,
        execution_state=state,
        work_registry=read_work_task_registry(project),
        project=project,
        capability_registry=registry,
    )

    assert [
        task.id
        for task in executable
        if "asset_production_workflow" in task.recommended_capabilities
    ] == ["T06"]
