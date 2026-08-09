"""Generic analytical-agent capability execution."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.capabilities import CapabilityDefinition, CapabilityType
from game_studio.domain.director import CapabilityExecutionArtifactResult
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults


class StructuredModel(Protocol):
    """Minimal structured model protocol used by capability execution."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class CapabilityExecutionModel(Protocol):
    """Minimal chat model protocol used by capability execution."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class CapabilityExecutionError(RuntimeError):
    """Raised when a capability cannot execute safely."""


class RawCapabilityExecutionResult(BaseModel):
    """LLM-facing generic artifact output schema."""

    artifact_markdown: str
    summary: str
    warnings: list[str] = Field(default_factory=list)


CAPABILITY_EXECUTION_LLM_SCHEMA = _strip_json_schema_defaults(
    RawCapabilityExecutionResult.model_json_schema()
)


def run_capability_agent(
    *,
    prompt: str,
    capability: CapabilityDefinition,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], CapabilityExecutionModel] | None = None,
) -> CapabilityExecutionArtifactResult:
    """Run one analytical agent capability with structured output."""
    if capability.type is not CapabilityType.AGENT:
        raise CapabilityExecutionError("Only agent capabilities can be executed here.")
    profile = capability.model_profile or ModelProfile.STANDARD
    try:
        model = (
            model_factory(profile)
            if model_factory
            else get_model(profile, model_selection)
        )
        structured_model = model.with_structured_output(
            CAPABILITY_EXECUTION_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(prompt)
    except Exception as error:
        raise CapabilityExecutionError(_provider_error_text(error)) from error
    try:
        raw = RawCapabilityExecutionResult.model_validate(response)
        return CapabilityExecutionArtifactResult.model_validate(raw.model_dump())
    except ValidationError as error:
        raise CapabilityExecutionError(
            f"Capability returned invalid structured output: {_sanitize_error(error)}"
        ) from error


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Capability model is unavailable. Choose a supported model."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Capability provider call failed: {_sanitize_error(error)}"


def _sanitize_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
