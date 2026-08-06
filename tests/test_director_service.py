import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.domain.project import BriefStatus
from game_studio.services.director import (
    DirectorError,
    build_director_input,
    run_director,
)
from tests.project_fixtures import make_director_result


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
    [BriefStatus.ACCEPTED, BriefStatus.NEEDS_CLARIFICATION, BriefStatus.REJECTED],
)
def test_director_result_statuses_validate(status: BriefStatus) -> None:
    result = make_director_result(status)

    assert result.status is status


def test_director_uses_standard_model_profile() -> None:
    used_profiles = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        return FakeModel(make_director_result())

    result = run_director(
        "A computer game about moon farming.", model_factory=model_factory
    )

    assert result.status is BriefStatus.ACCEPTED
    assert used_profiles == [ModelProfile.STANDARD]


def test_malformed_structured_output_is_handled() -> None:
    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel({"title": ""})

    with pytest.raises(DirectorError):
        run_director("A computer game about moon farming.", model_factory=model_factory)


def test_director_input_includes_previous_brief_and_feedback() -> None:
    current = make_director_result(BriefStatus.NEEDS_CLARIFICATION)

    prompt = build_director_input(
        original_request="Original game request",
        current_result=current,
        previous_feedback=["Make it slower"],
        new_feedback="No timer please",
    )

    assert "Original game request" in prompt
    assert "Current structured brief" in prompt
    assert "Make it slower" in prompt
    assert "No timer please" in prompt
