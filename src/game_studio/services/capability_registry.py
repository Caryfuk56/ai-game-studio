"""Capability registry loading and validation."""

from pydantic import ValidationError

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.services.prompts import load_prompt_json

CAPABILITY_REGISTRY_ASSET = "agents_tools_definition.json"
REQUIRED_PRODUCTION_PLANNING_CAPABILITIES = (
    "project_planner",
    "project_plan_reviewer",
    "git",
    "messenger",
)


class CapabilityRegistryError(RuntimeError):
    """Raised when the capability registry cannot be used."""


def load_capability_registry() -> CapabilityRegistry:
    """Load the trusted capability registry JSON."""
    try:
        return CapabilityRegistry.model_validate(
            load_prompt_json(CAPABILITY_REGISTRY_ASSET)
        )
    except (OSError, ValueError, ValidationError) as error:
        raise CapabilityRegistryError("Capability registry is invalid.") from error


def validate_required_production_planning_capabilities(
    registry: CapabilityRegistry,
) -> None:
    """Ensure the production-planning workflow has its required capabilities."""
    missing = [
        capability
        for capability in REQUIRED_PRODUCTION_PLANNING_CAPABILITIES
        if capability not in registry.available_names()
    ]
    if missing:
        raise CapabilityRegistryError(
            f"Required capabilities are missing: {', '.join(missing)}."
        )
