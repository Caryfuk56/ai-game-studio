import pytest

from game_studio.domain.capabilities import CapabilityDefinition, CapabilityType
from game_studio.domain.llm import ModelProfile
from game_studio.services.capability_execution import (
    CapabilityExecutionError,
    run_capability_agent,
)


class FakeStructuredModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.response = response
        self.input_text = ""

    def invoke(self, input: str):  # noqa: A002, ANN201
        self.input_text = input
        return self.response


class FakeModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.structured = FakeStructuredModel(response)
        self.schema = None
        self.method = None

    def with_structured_output(self, schema, *, method: str):  # noqa: ANN001, ANN201
        self.schema = schema
        self.method = method
        return self.structured


def make_capability(
    capability_type: CapabilityType = CapabilityType.AGENT,
) -> CapabilityDefinition:
    return CapabilityDefinition(
        name="game_designer",
        type=capability_type,
        description="Designs the game.",
        relative_path="design/game_designer.md",
        model_profile=ModelProfile.CHEAP,
    )


def test_capability_executor_uses_capability_model_profile() -> None:
    profiles = []
    model = FakeModel(
        {
            "artifact_markdown": "# Game Design\n",
            "summary": "Created the design.",
            "warnings": [],
        }
    )

    result = run_capability_agent(
        prompt="Create the design.",
        capability=make_capability(),
        model_factory=lambda profile: profiles.append(profile) or model,
    )

    assert profiles == [ModelProfile.CHEAP]
    assert model.method == "json_schema"
    assert model.structured.input_text == "Create the design."
    assert result.artifact_markdown == "# Game Design\n"


def test_capability_executor_rejects_tool_capabilities() -> None:
    with pytest.raises(CapabilityExecutionError, match="Only agent"):
        run_capability_agent(
            prompt="Do it.",
            capability=make_capability(CapabilityType.TOOL),
            model_factory=lambda profile: FakeModel({}),
        )


def test_capability_executor_rejects_invalid_structured_output() -> None:
    with pytest.raises(CapabilityExecutionError, match="invalid structured output"):
        run_capability_agent(
            prompt="Do it.",
            capability=make_capability(),
            model_factory=lambda profile: FakeModel({"summary": "missing artifact"}),
        )
