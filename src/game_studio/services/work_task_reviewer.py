"""Generic reviewer for completed work-task artifacts."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.capabilities import CapabilityDefinition
from game_studio.domain.director import (
    WorkTaskReviewResult,
    WorkTaskReviewSeverity,
    WorkTaskReviewVerdict,
    WorkTaskSpec,
)
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt
from game_studio.services.work_task_prompt_builder import PreparedExecutionContext


class StructuredModel(Protocol):
    """Minimal structured model protocol used by work-task review."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class WorkTaskReviewerModel(Protocol):
    """Minimal chat model protocol used by work-task review."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class WorkTaskReviewerError(RuntimeError):
    """Raised when work-task review cannot produce valid output."""


class RawReviewFinding(BaseModel):
    """LLM-facing review finding."""

    severity: str
    message: str
    suggested_correction: str | None = None


class RawReviewResult(BaseModel):
    """LLM-facing review result."""

    verdict: str
    summary: str
    findings: list[RawReviewFinding] = Field(default_factory=list)
    requested_corrections: list[str] = Field(default_factory=list)


WORK_TASK_REVIEW_LLM_SCHEMA = _strip_json_schema_defaults(
    RawReviewResult.model_json_schema()
)


def run_work_task_reviewer(
    *,
    work_task: WorkTaskSpec,
    capability: CapabilityDefinition,
    prepared_context: PreparedExecutionContext,
    generated_artifact: str,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], WorkTaskReviewerModel] | None = None,
) -> WorkTaskReviewResult:
    """Review one generated work-task artifact."""
    try:
        model = (
            model_factory(ModelProfile.REASONING)
            if model_factory
            else get_model(ModelProfile.REASONING, model_selection)
        )
        structured_model = model.with_structured_output(
            WORK_TASK_REVIEW_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_work_task_reviewer_input(
                work_task=work_task,
                capability=capability,
                prepared_context=prepared_context,
                generated_artifact=generated_artifact,
            )
        )
    except Exception as error:
        raise WorkTaskReviewerError(_provider_error_text(error)) from error
    try:
        raw = RawReviewResult.model_validate(response)
        result = WorkTaskReviewResult.model_validate(raw.model_dump())
        validate_review_result(result)
    except (ValidationError, ValueError) as error:
        raise WorkTaskReviewerError(
            f"Work Task Reviewer returned invalid output: {_sanitize_error(error)}"
        ) from error
    return result


def validate_review_result(result: WorkTaskReviewResult) -> None:
    """Validate verdict/finding consistency deterministically."""
    blocking = {
        WorkTaskReviewSeverity.CRITICAL,
        WorkTaskReviewSeverity.MAJOR,
        WorkTaskReviewSeverity.MEDIUM,
    }
    has_blocking = any(finding.severity in blocking for finding in result.findings)
    if has_blocking and result.verdict is not WorkTaskReviewVerdict.CHANGES_REQUESTED:
        raise ValueError("Blocking review findings require changes_requested.")
    if not result.findings and result.verdict is not WorkTaskReviewVerdict.APPROVED:
        raise ValueError("Reviews with no findings must be approved.")


def build_work_task_reviewer_input(
    *,
    work_task: WorkTaskSpec,
    capability: CapabilityDefinition,
    prepared_context: PreparedExecutionContext,
    generated_artifact: str,
) -> str:
    """Build the bounded reviewer prompt."""
    return "\n\n".join(
        [
            load_prompt("work_task_reviewer.md"),
            "WORK TASK",
            work_task.model_dump_json(indent=2),
            "ASSIGNED CAPABILITY",
            capability.model_dump_json(indent=2),
            "PROJECT CONTEXT",
            prepared_context.context_text,
            "GENERATED ARTIFACT",
            generated_artifact,
        ]
    )


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Work Task Reviewer model is unavailable. Choose a supported model."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Work Task Reviewer provider call failed: {_sanitize_error(error)}"


def _sanitize_error(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
