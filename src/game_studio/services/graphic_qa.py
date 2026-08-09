"""Graphic QA service for generated visual references."""

import base64
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaResult,
    GraphicQaSeverity,
    GraphicQaVerdict,
)
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol."""

    def invoke(self, input: Any) -> Any:
        """Invoke the structured model."""


class GraphicQaModel(Protocol):
    """Minimal chat model protocol."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class GraphicQaError(RuntimeError):
    """Raised when Graphic QA fails."""


class RawGraphicQaFinding(BaseModel):
    """LLM-facing QA finding."""

    severity: str
    message: str
    suggested_correction: str | None = None


class RawGraphicQaResult(BaseModel):
    """LLM-facing QA result."""

    verdict: str
    summary: str
    findings: list[RawGraphicQaFinding] = Field(default_factory=list)
    requested_corrections: list[str] = Field(default_factory=list)


GRAPHIC_QA_LLM_SCHEMA = _strip_json_schema_defaults(
    RawGraphicQaResult.model_json_schema()
)


def run_graphic_qa(
    *,
    project_context: str,
    prompt_result: GraphicPromptResult,
    image_bytes: bytes,
    mime_type: str,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], GraphicQaModel] | None = None,
) -> GraphicQaResult:
    """Review a generated image against the visual design context."""
    try:
        model = (
            model_factory(ModelProfile.REASONING)
            if model_factory
            else get_model(ModelProfile.REASONING, model_selection)
        )
        structured_model = model.with_structured_output(
            GRAPHIC_QA_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_graphic_qa_input(
                project_context=project_context,
                prompt_result=prompt_result,
                image_bytes=image_bytes,
                mime_type=mime_type,
            )
        )
    except Exception as error:
        raise GraphicQaError(_provider_error_text(error)) from error
    try:
        raw = RawGraphicQaResult.model_validate(response)
        result = GraphicQaResult.model_validate(raw.model_dump())
        validate_graphic_qa_result(result)
        return result
    except (ValidationError, ValueError) as error:
        raise GraphicQaError(
            f"Graphic QA returned invalid structured output: {_sanitize(error)}"
        ) from error


def validate_graphic_qa_result(result: GraphicQaResult) -> None:
    """Validate Graphic QA verdict/finding consistency deterministically."""
    blocking = {
        GraphicQaSeverity.CRITICAL,
        GraphicQaSeverity.MAJOR,
        GraphicQaSeverity.MEDIUM,
    }
    has_blocking = any(finding.severity in blocking for finding in result.findings)
    if has_blocking and result.verdict is GraphicQaVerdict.APPROVED:
        raise ValueError("Blocking Graphic QA findings cannot be approved.")
    if not result.findings and result.verdict is GraphicQaVerdict.CHANGES_REQUESTED:
        raise ValueError("Graphic QA changes_requested requires findings.")


def build_graphic_qa_input(
    *,
    project_context: str,
    prompt_result: GraphicPromptResult,
    image_bytes: bytes,
    mime_type: str,
) -> list[dict[str, Any]]:
    """Build a multimodal Graphic QA request payload."""
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "\n\n".join(
                        [
                            load_prompt("graphic_qa.md"),
                            "PROJECT CONTEXT",
                            project_context,
                            "IMAGE PROMPT",
                            prompt_result.model_dump_json(indent=2),
                        ]
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": f"data:{mime_type};base64,{encoded}",
                },
            ],
        }
    ]


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Graphic QA model is unavailable."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Graphic QA provider call failed: {_sanitize(error)}"


def _sanitize(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
