import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.services.visual_asset_requirement import (
    detect_explicit_visual_asset_requirements,
    run_visual_asset_requirement_decision,
)

EXPLICIT_VECTOR_ASSET_DESIGN = """
# Visual Design

## Dedicated Vector Asset Requirements (4 Items + 3 Rooms)

### Item Icons (SVG Vector Assets)

**Brass Key:** Antique ornate brass key icon (#C5A059).
**UV Lantern:** Victorian oil/lantern style icon with cyan glass tint (#20E2D7).
**Rune Codex:** Dark leather-bound book icon with gold corner trims.
**Silver Crest:** Engraved silver metallic shield/crest icon (#A3B18A).

### Room Background Graphics (3 Vector/Canvas Scenes)

**Entrance Foyer Background:** Wall layout, Library doorway, Master Sanctuary door,
Coat rack drawer hotspot area.
**Dark Library Background:** Bookshelves, Study Desk with box hotspot.
**Master Sanctuary Door Detail View:** Close-up lock face, crest receptacle slot,
3-digit combination tumbler.
"""


def test_explicit_vector_asset_requirements_force_visual_reference() -> None:
    decision = detect_explicit_visual_asset_requirements(EXPLICIT_VECTOR_ASSET_DESIGN)

    assert decision is not None
    assert decision.required is True
    assert decision.recommended_reference_type == "visual_asset_reference"
    assert "explicitly defines visual asset deliverables" in decision.reason


def test_explicit_asset_requirements_do_not_call_provider() -> None:
    def model_factory(profile: ModelProfile):  # noqa: ANN001
        pytest.fail("Explicit visual asset requirements should be deterministic.")

    decision = run_visual_asset_requirement_decision(
        project_brief_markdown="# Brief",
        visual_design_markdown=EXPLICIT_VECTOR_ASSET_DESIGN,
        model_factory=model_factory,
    )

    assert decision.required is True


def test_primitive_visual_design_can_defer_to_provider() -> None:
    class FakeStructuredModel:
        def invoke(self, input):  # noqa: ANN001
            return {
                "required": False,
                "reason": "Primitive Canvas shapes are enough.",
                "recommended_reference_type": "style_reference",
                "warnings": [],
            }

    class FakeModel:
        def with_structured_output(self, schema, *, method):  # noqa: ANN001
            return FakeStructuredModel()

    def model_factory(profile: ModelProfile):  # noqa: ANN001
        return FakeModel()

    decision = run_visual_asset_requirement_decision(
        project_brief_markdown="# Brief",
        visual_design_markdown="# Visual Design\n\nUse simple rectangles and text.",
        model_factory=model_factory,
    )

    assert decision.required is False
