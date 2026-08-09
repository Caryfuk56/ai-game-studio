"""Graphic Prompt Writer service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.config.image_models import GEMINI_3_1_FLASH_LITE_IMAGE_MODEL_ID
from game_studio.domain.director import WorkTaskSpec
from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.visual_reference import GraphicPromptResult
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt

ALLOWED_IMAGE_ASPECT_RATIOS = frozenset(
    {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}
)
ALLOWED_IMAGE_SIZES = frozenset({"1K", "2K", "4K"})


class StructuredModel(Protocol):
    """Minimal structured model protocol."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class GraphicPromptWriterModel(Protocol):
    """Minimal chat model protocol."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class GraphicPromptWriterError(RuntimeError):
    """Raised when prompt writing fails."""


class RawGraphicPromptResult(BaseModel):
    """LLM-facing graphic prompt schema."""

    prompt: str
    negative_prompt: str | None = None
    aspect_ratio: str = "1:1"
    image_size: str = "1K"
    intended_use: str = "visual_reference"
    visual_consistency_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


GRAPHIC_PROMPT_LLM_SCHEMA = _strip_json_schema_defaults(
    RawGraphicPromptResult.model_json_schema()
)


def run_graphic_prompt_writer(
    *,
    work_task: WorkTaskSpec,
    project_context: str,
    image_model: str,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], GraphicPromptWriterModel] | None = None,
) -> GraphicPromptResult:
    """Produce a validated image-generation prompt."""
    try:
        model = (
            model_factory(ModelProfile.STANDARD)
            if model_factory
            else get_model(ModelProfile.STANDARD, model_selection)
        )
        structured_model = model.with_structured_output(
            GRAPHIC_PROMPT_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_graphic_prompt_writer_input(
                work_task=work_task,
                project_context=project_context,
                image_model=image_model,
            )
        )
    except Exception as error:
        raise GraphicPromptWriterError(_provider_error_text(error)) from error
    try:
        raw = RawGraphicPromptResult.model_validate(response)
        prompt = GraphicPromptResult.model_validate(raw.model_dump())
        validate_graphic_prompt(prompt, image_model)
        return prompt
    except (ValidationError, ValueError) as error:
        raise GraphicPromptWriterError(
            f"Graphic Prompt Writer returned invalid output: {_sanitize(error)}"
        ) from error


def validate_graphic_prompt(prompt: GraphicPromptResult, image_model: str) -> None:
    """Validate prompt options against supported image-generation settings."""
    if prompt.aspect_ratio not in ALLOWED_IMAGE_ASPECT_RATIOS:
        raise ValueError(f"Unsupported image aspect ratio: {prompt.aspect_ratio}.")
    if prompt.image_size not in ALLOWED_IMAGE_SIZES:
        raise ValueError(f"Unsupported image size: {prompt.image_size}.")
    if (
        image_model == GEMINI_3_1_FLASH_LITE_IMAGE_MODEL_ID
        and prompt.image_size != "1K"
    ):
        raise ValueError("gemini-3.1-flash-lite-image supports only 1K output.")


def build_graphic_prompt_writer_input(
    *,
    work_task: WorkTaskSpec,
    project_context: str,
    image_model: str,
) -> str:
    """Build the bounded Graphic Prompt Writer prompt."""
    return "\n\n".join(
        [
            load_prompt("graphic_prompt_writer.md"),
            "WORK TASK",
            work_task.model_dump_json(indent=2),
            "CONFIGURED IMAGE MODEL",
            image_model,
            "PROJECT CONTEXT",
            project_context,
        ]
    )


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Graphic Prompt Writer model is unavailable."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Graphic Prompt Writer provider call failed: {_sanitize(error)}"


def _sanitize(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
