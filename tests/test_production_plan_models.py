import pytest
from pydantic import ValidationError

from game_studio.services.capability_registry import load_capability_registry
from game_studio.validation.production_plan import (
    ProductionPlanValidationError,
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
