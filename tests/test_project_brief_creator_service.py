import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.domain.project import BriefAnalysisStatus
from game_studio.services.project_brief_creator import (
    ProjectBriefCreatorError,
    build_project_brief_creator_input,
    run_project_brief_creator,
)
from tests.project_fixtures import make_project_brief_creator_result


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


@pytest.mark.parametrize(
    "status",
    [
        BriefAnalysisStatus.ACCEPTED,
        BriefAnalysisStatus.NEEDS_CLARIFICATION,
        BriefAnalysisStatus.REJECTED,
    ],
)
def test_project_brief_creator_result_statuses_validate(
    status: BriefAnalysisStatus,
) -> None:
    result = make_project_brief_creator_result(status)

    assert result.status is status


def test_project_brief_creator_uses_standard_model_profile() -> None:
    used_profiles = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        return FakeModel(make_project_brief_creator_result())

    result = run_project_brief_creator(
        "A computer game about moon farming.", model_factory=model_factory
    )

    assert result.status is BriefAnalysisStatus.ACCEPTED
    assert used_profiles == [ModelProfile.STANDARD]


def test_malformed_structured_output_is_handled() -> None:
    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel({"title": ""})

    with pytest.raises(ProjectBriefCreatorError):
        run_project_brief_creator(
            "A computer game about moon farming.",
            model_factory=model_factory,
        )


def test_project_brief_creator_input_includes_previous_brief_and_feedback() -> None:
    current = make_project_brief_creator_result(BriefAnalysisStatus.NEEDS_CLARIFICATION)

    prompt = build_project_brief_creator_input(
        original_request="Original game request",
        current_result=current,
        previous_feedback=["Make it slower"],
        new_feedback="No timer please",
    )

    assert "Original game request" in prompt
    assert "Current structured brief" in prompt
    assert "Make it slower" in prompt
    assert "No timer please" in prompt
    assert "Project Brief Creator" in prompt
