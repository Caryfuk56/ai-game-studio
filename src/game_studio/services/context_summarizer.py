"""Context Summarizer service for Director work preparation."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.director import (
    ContextSummary,
    SelectedTaskContext,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.production_plan import ProductionTask
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol used by the Context Summarizer."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class ContextSummarizerModel(Protocol):
    """Minimal chat model protocol used by the Context Summarizer."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class ContextSummarizerError(RuntimeError):
    """Raised when the Context Summarizer cannot produce valid output."""


class RawContextSummary(BaseModel):
    """LLM-facing context summary schema."""

    concise_summary: str
    preserved_requirements: list[str] = Field(default_factory=list)
    preserved_constraints: list[str] = Field(default_factory=list)
    referenced_artifacts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


CONTEXT_SUMMARY_LLM_SCHEMA = _strip_json_schema_defaults(
    RawContextSummary.model_json_schema()
)


def run_context_summarizer(
    *,
    selected_context: SelectedTaskContext,
    production_task: ProductionTask,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], ContextSummarizerModel] | None = None,
) -> ContextSummary:
    """Summarize selected task context with the cheap model profile."""
    try:
        model = (
            model_factory(ModelProfile.CHEAP)
            if model_factory
            else get_model(ModelProfile.CHEAP, model_selection)
        )
        structured_model = model.with_structured_output(
            CONTEXT_SUMMARY_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_context_summarizer_input(
                selected_context=selected_context,
                production_task=production_task,
            )
        )
    except Exception as error:
        raise ContextSummarizerError(_provider_error_text(error)) from error
    try:
        raw = RawContextSummary.model_validate(response)
        summary = ContextSummary.model_validate(raw.model_dump())
    except ValidationError as error:
        raise ContextSummarizerError(
            "Context Summarizer returned invalid structured output: "
            f"{_sanitize_error(error)}"
        ) from error

    missing_artifacts = sorted(
        set(production_task.required_inputs) - set(summary.referenced_artifacts)
    )
    if missing_artifacts:
        raise ContextSummarizerError(
            "Context Summarizer omitted required artifacts: "
            f"{', '.join(missing_artifacts)}."
        )
    return summary


def run_context_summarizer_for_work_task(
    *,
    selected_context: SelectedTaskContext,
    work_task: WorkTaskSpec,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], ContextSummarizerModel] | None = None,
) -> ContextSummary:
    """Summarize selected context for a prepared work task."""
    try:
        model = (
            model_factory(ModelProfile.CHEAP)
            if model_factory
            else get_model(ModelProfile.CHEAP, model_selection)
        )
        structured_model = model.with_structured_output(
            CONTEXT_SUMMARY_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            "\n\n".join(
                [
                    load_prompt("context_summarizer.md"),
                    "Prepared work task:",
                    work_task.model_dump_json(indent=2),
                    "Selected context:",
                    selected_context.model_dump_json(indent=2),
                ]
            )
        )
    except Exception as error:
        raise ContextSummarizerError(_provider_error_text(error)) from error
    try:
        raw = RawContextSummary.model_validate(response)
        summary = ContextSummary.model_validate(raw.model_dump())
    except ValidationError as error:
        raise ContextSummarizerError(
            "Context Summarizer returned invalid structured output: "
            f"{_sanitize_error(error)}"
        ) from error

    missing_artifacts = sorted(
        set(work_task.required_inputs) - set(summary.referenced_artifacts)
    )
    if missing_artifacts:
        raise ContextSummarizerError(
            "Context Summarizer omitted required artifacts: "
            f"{', '.join(missing_artifacts)}."
        )
    return summary


def build_context_summarizer_input(
    *,
    selected_context: SelectedTaskContext,
    production_task: ProductionTask,
) -> str:
    """Build the bounded Context Summarizer request payload."""
    return "\n\n".join(
        [
            load_prompt("context_summarizer.md"),
            "Selected production task:",
            production_task.model_dump_json(indent=2),
            "Selected context:",
            selected_context.model_dump_json(indent=2),
        ]
    )


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Context Summarizer model is unavailable. Choose a supported model."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Context Summarizer provider call failed: {_sanitize_error(error)}"


def _sanitize_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
