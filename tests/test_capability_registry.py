import pytest

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.services import capability_registry


def test_capability_registry_loads_existing_json() -> None:
    registry = capability_registry.load_capability_registry()

    assert "project_planner" in registry.available_names()
    assert "project_plan_reviewer" in registry.available_names()
    assert "messenger" in registry.available_names()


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
