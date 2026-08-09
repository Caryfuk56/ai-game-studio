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
from tests.test_director_service import create_production_ready_project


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
