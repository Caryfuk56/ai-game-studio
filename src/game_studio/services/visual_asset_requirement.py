"""Visual asset requirement decision service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.visual_reference import VisualAssetRequirementDecision
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class VisualAssetRequirementModel(Protocol):
    """Minimal chat model protocol."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class VisualAssetRequirementError(RuntimeError):
    """Raised when asset requirement evaluation fails."""


class RawVisualAssetRequirementDecision(BaseModel):
    """LLM-facing asset requirement schema."""

    required: bool
    reason: str
    recommended_reference_type: str = "style_reference"
    warnings: list[str] = Field(default_factory=list)


VISUAL_ASSET_REQUIREMENT_LLM_SCHEMA = _strip_json_schema_defaults(
    RawVisualAssetRequirementDecision.model_json_schema()
)

EXPLICIT_ASSET_REQUIREMENT_MARKERS = (
    "dedicated vector asset requirements",
    "svg vector assets",
    "vector asset requirements",
    "item icons",
    "room background graphics",
    "background graphics",
    "sprite requirements",
    "tileset requirements",
    "concept art requirements",
)

ASSET_REQUIREMENT_TERMS = (
    "svg",
    "vector asset",
    "icon",
    "background",
    "scene",
    "sprite",
    "tileset",
    "visual reference",
    "concept art",
)


def run_visual_asset_requirement_decision(
    *,
    project_brief_markdown: str,
    visual_design_markdown: str,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], VisualAssetRequirementModel] | None = None,
) -> VisualAssetRequirementDecision:
    """Decide whether a generated visual reference is needed."""
    if not visual_design_markdown.strip():
        raise VisualAssetRequirementError("visual-design.md is empty or missing.")
    deterministic_decision = detect_explicit_visual_asset_requirements(
        visual_design_markdown
    )
    if deterministic_decision is not None:
        return deterministic_decision
    try:
        model = (
            model_factory(ModelProfile.CHEAP)
            if model_factory
            else get_model(ModelProfile.CHEAP, model_selection)
        )
        structured_model = model.with_structured_output(
            VISUAL_ASSET_REQUIREMENT_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_visual_asset_requirement_input(
                project_brief_markdown=project_brief_markdown,
                visual_design_markdown=visual_design_markdown,
            )
        )
    except Exception as error:
        raise VisualAssetRequirementError(_provider_error_text(error)) from error
    try:
        raw = RawVisualAssetRequirementDecision.model_validate(response)
        return VisualAssetRequirementDecision.model_validate(raw.model_dump())
    except ValidationError as error:
        raise VisualAssetRequirementError(
            f"Asset requirement decision returned invalid output: {_sanitize(error)}"
        ) from error


def detect_explicit_visual_asset_requirements(
    visual_design_markdown: str,
) -> VisualAssetRequirementDecision | None:
    """Return a required decision when the visual design names asset deliverables."""
    normalized = " ".join(visual_design_markdown.lower().split())
    matched_markers = [
        marker for marker in EXPLICIT_ASSET_REQUIREMENT_MARKERS if marker in normalized
    ]
    if matched_markers or _has_named_asset_requirement(normalized):
        signal = ", ".join(matched_markers) if matched_markers else "asset requirements"
        reason = (
            "visual-design.md explicitly defines visual asset deliverables "
            "for the generated game, so the visual reference workflow must run. "
            f"Matched requirement signal: {signal}."
        )
        return VisualAssetRequirementDecision(
            required=True,
            reason=reason,
            recommended_reference_type="visual_asset_reference",
            warnings=[
                "The workflow creates a reference image, not final SVG or Canvas "
                "source assets."
            ],
        )
    return None


def _has_named_asset_requirement(normalized_markdown: str) -> bool:
    return "requirement" in normalized_markdown and any(
        term in normalized_markdown for term in ASSET_REQUIREMENT_TERMS
    )


def build_visual_asset_requirement_input(
    *,
    project_brief_markdown: str,
    visual_design_markdown: str,
) -> str:
    """Build the bounded visual asset requirement prompt."""
    return "\n\n".join(
        [
            load_prompt("visual_asset_requirement.md"),
            "APPROVED PROJECT BRIEF",
            project_brief_markdown.strip(),
            "VISUAL DESIGN",
            visual_design_markdown.strip(),
        ]
    )


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Visual asset requirement model is unavailable."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Visual asset requirement provider call failed: {_sanitize(error)}"


def _sanitize(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
