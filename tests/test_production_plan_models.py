import pytest
from pydantic import ValidationError

from game_studio.domain.production_plan import (
    ProductionMilestone,
    ProductionPlan,
    ProductionPlanProject,
    ProductionRisk,
    ProductionTask,
    ProductionTaskStatus,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.validation.production_plan import (
    ProductionPlanValidationError,
    add_asset_production_workflow_task,
    add_visual_reference_workflow_task,
    validate_generated_production_plan,
)
from tests.project_fixtures import make_production_plan


def test_valid_production_plan_validates() -> None:
    plan = make_production_plan()

    assert plan.tasks[0].status.value == "ready"
    validate_generated_production_plan(plan, load_capability_registry())


def test_unavailable_capabilities_are_rejected_by_validation_helper() -> None:
    plan = make_production_plan("imaginary_agent")

    with pytest.raises(ValueError):
        plan.ensure_capabilities_available({"game_designer"})

    with pytest.raises(ProductionPlanValidationError):
        validate_generated_production_plan(plan, load_capability_registry())


def test_asymmetric_task_dependencies_are_rejected() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"].append(
        {
            "id": "T02",
            "name": "Build game",
            "description": "Implement the game.",
            "recommended_capabilities": ["code_workflow"],
            "required_inputs": ["game-design.md"],
            "outputs": ["playable game build"],
            "acceptance_criteria": ["The game runs."],
            "blocked_by": ["T01"],
            "blocks": [],
            "milestone": "M01",
            "status": "pending",
        }
    )

    with pytest.raises(ValidationError):
        type(make_production_plan()).model_validate(payload)


def test_invalid_required_input_reference_is_rejected() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][1]["required_inputs"] = ["project-plan.md"]
    plan = type(make_production_plan()).model_validate(payload)

    with pytest.raises(ProductionPlanValidationError):
        validate_generated_production_plan(plan, load_capability_registry())


def test_vague_required_input_is_rejected_with_debug_detail() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][1]["required_inputs"] = ["project repository"]
    plan = type(make_production_plan()).model_validate(payload)

    with pytest.raises(ProductionPlanValidationError) as error:
        validate_generated_production_plan(plan, load_capability_registry())

    message = str(error.value)
    assert "project repository" in message
    assert "unsupported required input artifact names" in message
    assert "concrete project artifact filenames" in message


def test_vague_output_artifact_is_rejected() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][1]["outputs"] = ["playable game build"]
    plan = type(make_production_plan()).model_validate(payload)

    with pytest.raises(ProductionPlanValidationError) as error:
        validate_generated_production_plan(plan, load_capability_registry())

    assert "unsupported output artifact names" in str(error.value)


def test_output_from_earlier_task_is_accepted_as_required_input() -> None:
    plan = make_production_plan()

    validate_generated_production_plan(plan, load_capability_registry())


def test_known_initial_artifacts_are_accepted() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][0]["required_inputs"] = [
        "project-brief.md",
        "production-plan.json",
    ]
    plan = type(make_production_plan()).model_validate(payload)

    validate_generated_production_plan(plan, load_capability_registry())


def test_broken_dependency_reference_is_rejected() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][1]["blocked_by"] = ["T99"]

    with pytest.raises(ValidationError):
        type(make_production_plan()).model_validate(payload)


def test_dependency_cycle_is_rejected() -> None:
    payload = make_production_plan().model_dump()
    payload["tasks"][0]["blocked_by"] = ["T02"]
    payload["tasks"][0]["blocks"] = ["T02"]
    payload["tasks"][0]["status"] = "pending"
    payload["tasks"][1]["blocked_by"] = ["T01"]
    payload["tasks"][1]["blocks"] = ["T01"]
    plan = type(make_production_plan()).model_validate(payload)

    with pytest.raises(ProductionPlanValidationError):
        validate_generated_production_plan(plan, load_capability_registry())


def test_visual_design_plan_gets_visual_reference_workflow_task() -> None:
    plan = make_visual_design_plan()
    registry = load_capability_registry()

    augmented = add_visual_reference_workflow_task(plan, registry)

    visual_reference_task = augmented.tasks[2]
    assert visual_reference_task.recommended_capabilities == [
        "visual_reference_workflow"
    ]
    assert visual_reference_task.required_inputs == [
        "project-brief.md",
        "game-design.md",
        "visual-design.md",
    ]
    assert visual_reference_task.outputs == [
        "visual-reference.png",
        "visual-reference.json",
    ]
    assert visual_reference_task.blocked_by == ["T02"]
    assert "T03" in augmented.tasks[1].blocks
    validate_generated_production_plan(augmented, registry)


def test_visual_reference_workflow_is_not_duplicated() -> None:
    plan = make_visual_design_plan()
    registry = load_capability_registry()
    augmented = add_visual_reference_workflow_task(plan, registry)

    second = add_visual_reference_workflow_task(augmented, registry)

    assert [task.id for task in second.tasks] == ["T01", "T02", "T03"]


def test_visual_reference_workflow_blocks_visual_reference_consumers() -> None:
    plan = make_visual_reference_consumer_plan()
    registry = load_capability_registry()

    augmented = add_visual_reference_workflow_task(plan, registry)

    visual_task = next(task for task in augmented.tasks if task.id == "T04")
    consumer_task = next(task for task in augmented.tasks if task.id == "T03")
    visual_design_task = next(task for task in augmented.tasks if task.id == "T02")
    assert visual_task.recommended_capabilities == ["visual_reference_workflow"]
    assert visual_task.blocked_by == ["T02"]
    assert visual_task.blocks == ["T03"]
    assert consumer_task.blocked_by == ["T02", "T04"]
    assert set(visual_design_task.blocks) == {"T03", "T04"}
    validate_generated_production_plan(augmented, registry)


def test_plain_plan_does_not_gain_visual_reference_workflow() -> None:
    plan = make_production_plan()

    augmented = add_visual_reference_workflow_task(plan, load_capability_registry())

    assert augmented == plan


def test_asset_production_is_inserted_before_code_workflow() -> None:
    registry = load_capability_registry()
    plan = make_visual_reference_to_code_plan()

    augmented = add_asset_production_workflow_task(plan, registry)

    asset_task = next(
        task
        for task in augmented.tasks
        if "asset_production_workflow" in task.recommended_capabilities
    )
    code_task = next(
        task
        for task in augmented.tasks
        if "code_workflow" in task.recommended_capabilities
    )
    assert asset_task.outputs == ["asset-manifest.json"]
    assert "visual-reference.png" not in asset_task.required_inputs
    assert "visual-reference.json" not in asset_task.required_inputs
    assert asset_task.id in code_task.blocked_by
    assert "asset-manifest.json" in code_task.required_inputs
    validate_generated_production_plan(augmented, registry)


def make_visual_design_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a small puzzle game.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Design ready",
                description="Game and visual design are ready.",
                acceptance_criteria=["Design artifacts exist."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Define game design",
                description="Create game-design.md.",
                recommended_capabilities=["game_designer"],
                required_inputs=["project-brief.md"],
                outputs=["game-design.md"],
                acceptance_criteria=["Game design exists."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Define visual direction",
                description="Create visual-design.md.",
                recommended_capabilities=["art_director"],
                required_inputs=["project-brief.md", "game-design.md"],
                outputs=["visual-design.md"],
                acceptance_criteria=["Visual design exists."],
                blocked_by=["T01"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[
            ProductionRisk(
                id="R01",
                description="Visual scope could grow.",
                severity="low",
                mitigation="Keep visual reference to one image.",
            )
        ],
    )


def make_visual_reference_consumer_plan() -> ProductionPlan:
    plan = make_visual_design_plan()
    tasks = [
        *plan.tasks,
        ProductionTask(
            id="T03",
            name="Prepare implementation tasks",
            description="Create implementation-tasks.json.",
            recommended_capabilities=["task_planner"],
            required_inputs=[
                "project-brief.md",
                "game-design.md",
                "visual-design.md",
                "visual-reference.png",
            ],
            outputs=["implementation-tasks.json"],
            acceptance_criteria=["Implementation tasks exist."],
            blocked_by=["T02"],
            blocks=[],
            milestone="M01",
            status=ProductionTaskStatus.PENDING,
        ),
    ]
    tasks[1] = tasks[1].model_copy(update={"blocks": ["T03"]})
    return plan.model_copy(update={"tasks": tasks})


def make_visual_reference_to_code_plan() -> ProductionPlan:
    plan = make_visual_design_plan()
    visual_reference = ProductionTask(
        id="T03",
        name="Create visual reference",
        description="Create visual-reference.png.",
        recommended_capabilities=["visual_reference_workflow"],
        required_inputs=["project-brief.md", "game-design.md", "visual-design.md"],
        outputs=["visual-reference.png", "visual-reference.json"],
        acceptance_criteria=["Visual reference exists."],
        blocked_by=["T02"],
        blocks=["T04"],
        milestone="M01",
        status=ProductionTaskStatus.PENDING,
    )
    implementation_tasks = ProductionTask(
        id="T04",
        name="Prepare implementation tasks",
        description="Create implementation-tasks.json.",
        recommended_capabilities=["task_planner"],
        required_inputs=["project-brief.md", "game-design.md", "visual-design.md"],
        outputs=["implementation-tasks.json"],
        acceptance_criteria=["Implementation tasks exist."],
        blocked_by=["T03"],
        blocks=["T05"],
        milestone="M01",
        status=ProductionTaskStatus.PENDING,
    )
    code_task = ProductionTask(
        id="T05",
        name="Implement game",
        description="Create the playable game.",
        recommended_capabilities=["code_workflow"],
        required_inputs=["implementation-tasks.json"],
        outputs=["playable-game-build.md"],
        acceptance_criteria=["Playable build exists."],
        blocked_by=["T04"],
        blocks=[],
        milestone="M01",
        status=ProductionTaskStatus.PENDING,
    )
    tasks = [
        plan.tasks[0],
        plan.tasks[1].model_copy(update={"blocks": ["T03"]}),
        visual_reference,
        implementation_tasks,
        code_task,
    ]
    return plan.model_copy(update={"tasks": tasks})
