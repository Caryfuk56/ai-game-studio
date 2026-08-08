"""Domain contracts for the studio capability registry."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from game_studio.domain.llm import ModelProfile


class CapabilityType(StrEnum):
    """Kinds of studio capabilities exposed to planning."""

    AGENT = "agent"
    WORKFLOW = "workflow"
    TOOL = "tool"


class CapabilityDefinition(BaseModel):
    """One available studio capability."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    type: CapabilityType
    description: str = Field(min_length=1, max_length=1000)
    relative_path: str | None = Field(default=None, max_length=300)
    when_to_use: list[str] = Field(default_factory=list, max_length=12)
    when_not_to_use: list[str] = Field(default_factory=list, max_length=12)
    inputs: list[str] = Field(default_factory=list, max_length=20)
    outputs: list[str] = Field(default_factory=list, max_length=20)
    model_profile: ModelProfile | None = None
    capabilities: list[str] = Field(default_factory=list, max_length=20)

    @field_validator(
        "when_to_use",
        "when_not_to_use",
        "inputs",
        "outputs",
        "capabilities",
    )
    @classmethod
    def validate_list_items(cls, value: list[str]) -> list[str]:
        """Reject blank registry list items."""
        for item in value:
            if not item.strip():
                raise ValueError("Capability registry items must not be blank.")
        return value


class CapabilityRegistry(BaseModel):
    """Validated capability registry."""

    model_config = ConfigDict(frozen=True)

    capabilities: list[CapabilityDefinition] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_names(self) -> "CapabilityRegistry":
        """Ensure capability names are unique."""
        names = [capability.name for capability in self.capabilities]
        if len(names) != len(set(names)):
            raise ValueError("Capability names must be unique.")
        return self

    def available_names(self) -> set[str]:
        """Return all available capability names."""
        return {capability.name for capability in self.capabilities}

    def require(self, name: str) -> CapabilityDefinition:
        """Return a required capability or raise a clear error."""
        for capability in self.capabilities:
            if capability.name == name:
                return capability
        raise ValueError(f"Required capability is missing: {name}.")
