import pytest

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.services import capability_registry


def test_capability_registry_loads_existing_json() -> None:
    registry = capability_registry.load_capability_registry()

    assert "project_planner" in registry.available_names()
    assert "project_plan_reviewer" in registry.available_names()
    assert "messenger" in registry.available_names()


def test_workflow_capability_contracts_use_artifact_names() -> None:
    registry = capability_registry.load_capability_registry()
    workflow_names = {
        "task_planner",
        "code_workflow",
        "qa_workflow",
        "visual_reference_workflow",
        "asset_production_workflow",
    }
    workflow_terms = [
        term
        for capability in registry.capabilities
        if capability.name in workflow_names
        for term in [*capability.inputs, *capability.outputs]
    ]
    workflow_text = " ".join(workflow_terms)

    assert "project repository" not in workflow_text
    assert "implementation tasks" not in workflow_text
    assert "playable game build" not in workflow_text


def test_visual_reference_capabilities_are_registered() -> None:
    registry = capability_registry.load_capability_registry()

    assert "visual_reference_workflow" in registry.available_names()
    assert "graphic_prompt_writer" in registry.available_names()
    assert "graphic_qa" in registry.available_names()
    assert "image_generator" in registry.available_names()


def test_asset_production_capabilities_are_registered() -> None:
    registry = capability_registry.load_capability_registry()

    assert "asset_task_creator" in registry.available_names()
    assert "asset_production_workflow" in registry.available_names()


def test_duplicate_capability_names_are_rejected() -> None:
    payload = {
        "capabilities": [
            {
                "name": "git",
                "type": "tool",
                "description": "First",
            },
            {
                "name": "git",
                "type": "tool",
                "description": "Second",
            },
        ]
    }

    with pytest.raises(ValueError):
        CapabilityRegistry.model_validate(payload)


def test_required_production_planning_capabilities_are_checked() -> None:
    registry = CapabilityRegistry.model_validate(
        {
            "capabilities": [
                {
                    "name": "project_planner",
                    "type": "agent",
                    "description": "Planner",
                }
            ]
        }
    )

    with pytest.raises(capability_registry.CapabilityRegistryError):
        capability_registry.validate_required_production_planning_capabilities(registry)
