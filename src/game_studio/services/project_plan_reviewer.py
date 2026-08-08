"""Project Plan Reviewer service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.production_plan import PlanReviewResult, ProductionPlan
from game_studio.services.llm import get_model
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol used by review services."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class ProjectPlanReviewerModel(Protocol):
    """Minimal chat model protocol used by the Project Plan Reviewer."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class ProjectPlanReviewerError(RuntimeError):
    """Raised when the Project Plan Reviewer cannot produce valid output."""


def _strip_json_schema_defaults(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_json_schema_defaults(item)
            for key, item in value.items()
            if key != "default"
        }
    if isinstance(value, list):
        return [_strip_json_schema_defaults(item) for item in value]
    return value


class RawPlanReviewFinding(BaseModel):
    """LLM-facing review finding without provider-hostile constraints."""

    severity: str
    message: str


class RawPlanReviewResult(BaseModel):
    """LLM-facing review schema."""

    verdict: str
    summary: str
    findings: list[RawPlanReviewFinding] = Field(default_factory=list)
    requested_changes: list[str] = Field(default_factory=list)


PLAN_REVIEW_LLM_SCHEMA = _strip_json_schema_defaults(
    RawPlanReviewResult.model_json_schema()
)


def run_project_plan_reviewer(
    *,
    brief_markdown: str,
    production_plan: ProductionPlan,
    capability_registry: CapabilityRegistry,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], ProjectPlanReviewerModel] | None = None,
) -> PlanReviewResult:
    """Invoke the project plan reviewer with structured output."""
    try:
        model = (
            model_factory(ModelProfile.REASONING)
            if model_factory
            else get_model(ModelProfile.REASONING, model_selection)
        )
        structured_model = model.with_structured_output(
            PLAN_REVIEW_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_project_plan_reviewer_input(
                brief_markdown=brief_markdown,
                production_plan=production_plan,
                capability_registry=capability_registry,
            )
        )
    except Exception as error:
        raise ProjectPlanReviewerError(_reviewer_provider_error_text(error)) from error
    try:
        raw_review = RawPlanReviewResult.model_validate(response)
        return PlanReviewResult.model_validate(raw_review.model_dump())
    except ValidationError as error:
        raise ProjectPlanReviewerError(
            "Project Plan Reviewer returned invalid structured output: "
            f"{_sanitize_validation_error(error)}"
        ) from error


def _reviewer_provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return (
            "Project Plan Reviewer model is unavailable. Choose a supported Gemini "
            "model in Settings, such as gemini-3.6-flash, and try again."
        )
    if "DEADLINE_EXCEEDED" in text or "deadline" in text.lower():
        return (
            "Project Plan Reviewer provider call timed out before Gemini completed. "
            f"{_sanitize_provider_error(error)}"
        )
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return (
        f"Project Plan Reviewer provider call failed: {_sanitize_provider_error(error)}"
    )


def _sanitize_provider_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]


def _sanitize_validation_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    return text[:800]


def build_project_plan_reviewer_input(
    *,
    brief_markdown: str,
    production_plan: ProductionPlan,
    capability_registry: CapabilityRegistry,
) -> str:
    """Build the bounded Project Plan Reviewer request payload."""
    return "\n\n".join(
        [
            load_prompt("planning/project_plan_reviewer.md"),
            "Approved Project Brief:",
            brief_markdown.strip(),
            "Generated production plan:",
            production_plan.model_dump_json(indent=2),
            "Studio capability registry:",
            capability_registry.model_dump_json(indent=2),
        ]
    )
