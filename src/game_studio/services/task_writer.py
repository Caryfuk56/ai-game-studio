"""Task Writer service for Director work preparation."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.capabilities import CapabilityDefinition
from game_studio.domain.director import (
    ContextSummary,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.production_plan import ProductionTask
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol used by the Task Writer."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class TaskWriterModel(Protocol):
    """Minimal chat model protocol used by the Task Writer."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class TaskWriterError(RuntimeError):
    """Raised when the Task Writer cannot produce valid output."""


class RawWorkTaskSpec(BaseModel):
    """LLM-facing work-task schema."""

    id: str
    title: str
    source_task_id: str
    assigned_capability: str
    goal: str
    summary: str
    instructions: list[str] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    estimated_complexity: str
    estimated_effort: int
    warnings: list[str] = Field(default_factory=list)


WORK_TASK_LLM_SCHEMA = _strip_json_schema_defaults(RawWorkTaskSpec.model_json_schema())


def run_task_writer(
    *,
    work_task_id: str,
    production_task: ProductionTask,
    context_summary: ContextSummary,
    capability: CapabilityDefinition,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], TaskWriterModel] | None = None,
) -> WorkTaskSpec:
    """Write one structured work-task specification."""
    profile = capability.model_profile or ModelProfile.STANDARD
    try:
        model = (
            model_factory(profile)
            if model_factory
            else get_model(profile, model_selection)
        )
        structured_model = model.with_structured_output(
            WORK_TASK_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_task_writer_input(
                work_task_id=work_task_id,
                production_task=production_task,
                context_summary=context_summary,
                capability=capability,
            )
        )
    except Exception as error:
        raise TaskWriterError(_provider_error_text(error)) from error
    try:
        raw = RawWorkTaskSpec.model_validate(response)
        spec = WorkTaskSpec.model_validate(raw.model_dump())
    except ValidationError as error:
        raise TaskWriterError(
            f"Task Writer returned invalid structured output: {_sanitize_error(error)}"
        ) from error

    _validate_task_writer_preserved_inputs(
        spec,
        production_task,
        capability,
        work_task_id,
    )
    return spec


def build_task_writer_input(
    *,
    work_task_id: str,
    production_task: ProductionTask,
    context_summary: ContextSummary,
    capability: CapabilityDefinition,
) -> str:
    """Build the bounded Task Writer request payload."""
    return "\n\n".join(
        [
            load_prompt("task_writer.md"),
            "Work task ID:",
            work_task_id,
            "Selected production task:",
            production_task.model_dump_json(indent=2),
            "Summarized context:",
            context_summary.model_dump_json(indent=2),
            "Assigned capability:",
            capability.model_dump_json(indent=2),
            "Expected outputs:",
            "\n".join(production_task.outputs),
            "Acceptance criteria:",
            "\n".join(production_task.acceptance_criteria),
        ]
    )


def _validate_task_writer_preserved_inputs(
    spec: WorkTaskSpec,
    production_task: ProductionTask,
    capability: CapabilityDefinition,
    work_task_id: str | None = None,
) -> None:
    if work_task_id is not None and spec.id != work_task_id:
        raise TaskWriterError("Task Writer changed the work task ID.")
    if spec.source_task_id != production_task.id:
        raise TaskWriterError("Task Writer changed the source production task ID.")
    if spec.assigned_capability != capability.name:
        raise TaskWriterError("Task Writer changed the assigned capability.")
    if spec.expected_outputs != production_task.outputs:
        raise TaskWriterError("Task Writer changed expected outputs.")
    if spec.acceptance_criteria != production_task.acceptance_criteria:
        raise TaskWriterError("Task Writer changed acceptance criteria.")
    if spec.required_inputs != production_task.required_inputs:
        raise TaskWriterError("Task Writer changed required inputs.")


def render_work_task_json(spec: WorkTaskSpec) -> str:
    """Render a work-task specification as JSON."""
    return spec.model_dump_json(indent=2)


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Task Writer model is unavailable. Choose a supported model."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Task Writer provider call failed: {_sanitize_error(error)}"


def _sanitize_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
