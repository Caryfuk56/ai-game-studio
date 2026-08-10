"""Project Planner service for production-plan creation."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.production_plan import PlanReviewResult, ProductionPlan
from game_studio.services.llm import get_model
from game_studio.services.prompts import load_prompt
from game_studio.validation.production_plan import (
    ProductionPlanValidationError,
    add_asset_production_workflow_task,
    add_visual_reference_workflow_task,
    validate_generated_production_plan,
)


class StructuredModel(Protocol):
    """Minimal structured model protocol used by planning services."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class ProductionPlannerModel(Protocol):
    """Minimal chat model protocol used by the Project Planner."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class ProductionPlannerError(RuntimeError):
    """Raised when the Project Planner cannot produce a valid plan."""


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


class RawProductionPlanProject(BaseModel):
    """LLM-facing project summary without provider-hostile constraints."""

    title: str
    summary: str


class RawProductionMilestone(BaseModel):
    """LLM-facing milestone without provider-hostile constraints."""

    id: str
    name: str
    description: str
    acceptance_criteria: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    status: str = "pending"


class RawProductionTask(BaseModel):
    """LLM-facing task without provider-hostile constraints."""

    id: str
    name: str
    description: str
    recommended_capabilities: list[str]
    required_inputs: list[str] = Field(default_factory=list)
    outputs: list[str]
    acceptance_criteria: list[str]
    blocked_by: list[str] = Field(default_factory=list)
    blocks: list[str] = Field(default_factory=list)
    milestone: str
    status: str


class RawProductionRisk(BaseModel):
    """LLM-facing risk without provider-hostile constraints."""

    id: str
    description: str
    severity: str
    mitigation: str


class RawProductionPlan(BaseModel):
    """LLM-facing production plan schema."""

    project: RawProductionPlanProject
    milestones: list[RawProductionMilestone]
    tasks: list[RawProductionTask]
    risks: list[RawProductionRisk] = Field(default_factory=list)


PRODUCTION_PLAN_LLM_SCHEMA = _strip_json_schema_defaults(
    RawProductionPlan.model_json_schema()
)


def run_project_planner(
    *,
    brief_markdown: str,
    capability_registry: CapabilityRegistry,
    previous_plan: ProductionPlan | None = None,
    review_result: PlanReviewResult | None = None,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], ProductionPlannerModel] | None = None,
) -> ProductionPlan:
    """Invoke the project planner with structured output."""
    try:
        model = (
            model_factory(ModelProfile.REASONING)
            if model_factory
            else get_model(ModelProfile.REASONING, model_selection)
        )
        structured_model = model.with_structured_output(
            PRODUCTION_PLAN_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_project_planner_input(
                brief_markdown=brief_markdown,
                capability_registry=capability_registry,
                previous_plan=previous_plan,
                review_result=review_result,
            )
        )
    except Exception as error:
        raise ProductionPlannerError(_planner_provider_error_text(error)) from error
    try:
        raw_plan = RawProductionPlan.model_validate(response)
        plan = ProductionPlan.model_validate(raw_plan.model_dump())
        plan = add_visual_reference_workflow_task(plan, capability_registry)
        plan = add_asset_production_workflow_task(plan, capability_registry)
        validate_generated_production_plan(plan, capability_registry)
    except (
        ProductionPlanValidationError,
        ValidationError,
        ValueError,
    ) as error:
        raise ProductionPlannerError(_planner_validation_error_text(error)) from error
    return plan


def _planner_validation_error_text(error: Exception) -> str:
    return (
        "Project Planner returned a production plan that failed deterministic "
        "validation. What happened: "
        f"{_sanitize_validation_error(error)} "
        "Likely cause: the model used a vague workflow resource or a filename "
        "that the Director cannot read as a project artifact. Fix: regenerate "
        "the plan with required_inputs and outputs as concrete artifact filenames "
        "such as project-brief.md, production-plan.json, game-design.md, "
        "technical-design.md, implementation-tasks.json, playable-game-build.md, "
        "qa-results.json, or qa-report.md."
    )


def _planner_provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return (
            "Project Planner model is unavailable. Choose a supported Gemini model "
            "in Settings, such as gemini-3.6-flash, and try again."
        )
    if "DEADLINE_EXCEEDED" in text or "deadline" in text.lower():
        return (
            "Project Planner provider call timed out before Gemini completed. "
            f"{_sanitize_provider_error(error)}"
        )
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Project Planner provider call failed: {_sanitize_provider_error(error)}"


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


def build_project_planner_input(
    *,
    brief_markdown: str,
    capability_registry: CapabilityRegistry,
    previous_plan: ProductionPlan | None,
    review_result: PlanReviewResult | None,
) -> str:
    """Build the bounded Project Planner request payload."""
    parts = [
        load_prompt("production_planner.md"),
        "Approved Project Brief:",
        brief_markdown.strip(),
        "Studio capability registry:",
        capability_registry.model_dump_json(indent=2),
    ]
    if previous_plan is not None:
        parts.extend(
            [
                "Previous production plan:",
                previous_plan.model_dump_json(indent=2),
            ]
        )
    if review_result is not None:
        parts.extend(
            [
                "Project Plan Reviewer feedback:",
                review_result.model_dump_json(indent=2),
            ]
        )
    return "\n\n".join(parts)
