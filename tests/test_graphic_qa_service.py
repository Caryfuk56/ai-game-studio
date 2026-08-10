from game_studio.domain.llm import ModelProfile
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaVerdict,
)
from game_studio.services.graphic_qa import run_graphic_qa


class FakeStructuredModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.response = response

    def invoke(self, input):  # noqa: ANN001
        self.input = input
        return self.response


class FakeModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.response = response

    def with_structured_output(self, schema, *, method):  # noqa: ANN001
        assert method == "json_schema"
        return FakeStructuredModel(self.response)


def test_graphic_qa_approved_with_blocking_findings_becomes_changes_requested() -> None:
    profiles = []
    response = {
        "verdict": "approved",
        "summary": "Looks usable, but the silhouette is wrong.",
        "findings": [
            {
                "severity": "major",
                "message": "The key silhouette is unclear.",
                "suggested_correction": "Make the silhouette read as a key.",
            }
        ],
        "requested_corrections": [],
    }

    result = run_graphic_qa(
        project_context="Visual design requires a clear key icon.",
        prompt_result=GraphicPromptResult(prompt="Create a brass key icon."),
        image_bytes=b"\x89PNG\r\nasset",
        mime_type="image/png",
        model_factory=lambda profile: profiles.append(profile) or FakeModel(response),
    )

    assert profiles == [ModelProfile.REASONING]
    assert result.verdict is GraphicQaVerdict.CHANGES_REQUESTED
    assert result.requested_corrections == ["Make the silhouette read as a key."]
