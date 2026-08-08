import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.domain.production_plan import PlanReviewVerdict
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.project_plan_reviewer import (
    PLAN_REVIEW_LLM_SCHEMA,
    ProjectPlanReviewerError,
    build_project_plan_reviewer_input,
    run_project_plan_reviewer,
)
from tests.project_fixtures import make_plan_review, make_production_plan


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


def test_project_plan_reviewer_uses_reasoning_model_profile() -> None:
    registry = load_capability_registry()
    used_profiles = []
    used_schemas = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        model = FakeModel(make_plan_review().model_dump())
        original = model.with_structured_output

        def with_structured_output(schema, *, method):  # noqa: ANN001
            used_schemas.append(schema)
            return original(schema, method=method)

        model.with_structured_output = with_structured_output
        return model

    review = run_project_plan_reviewer(
        brief_markdown="# Brief",
        production_plan=make_production_plan(),
        capability_registry=registry,
        model_factory=model_factory,
    )

    assert review.verdict is PlanReviewVerdict.APPROVED
    assert used_profiles == [ModelProfile.REASONING]
    assert used_schemas == [PLAN_REVIEW_LLM_SCHEMA]


def test_project_plan_reviewer_handles_malformed_output() -> None:
    registry = load_capability_registry()

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel({"verdict": "approved"})

    with pytest.raises(ProjectPlanReviewerError):
        run_project_plan_reviewer(
            brief_markdown="# Brief",
            production_plan=make_production_plan(),
            capability_registry=registry,
            model_factory=model_factory,
        )


def test_project_plan_reviewer_accepts_missing_optional_lists() -> None:
    registry = load_capability_registry()
    response = make_plan_review().model_dump()
    response.pop("findings")
    response.pop("requested_changes")

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(response)

    review = run_project_plan_reviewer(
        brief_markdown="# Brief",
        production_plan=make_production_plan(),
        capability_registry=registry,
        model_factory=model_factory,
    )

    assert review.findings == []
    assert review.requested_changes == []


def test_project_plan_reviewer_provider_not_found_is_controlled() -> None:
    registry = load_capability_registry()

    class FailingModel:
        def with_structured_output(self, schema, *, method):  # noqa: ANN001
            raise RuntimeError("404 NOT_FOUND: model is not found")

    def model_factory(profile: ModelProfile):  # noqa: ANN001
        return FailingModel()

    with pytest.raises(ProjectPlanReviewerError) as error:
        run_project_plan_reviewer(
            brief_markdown="# Brief",
            production_plan=make_production_plan(),
            capability_registry=registry,
            model_factory=model_factory,
        )

    assert "model is unavailable" in str(error.value)


def test_project_plan_reviewer_provider_error_includes_sanitized_detail() -> None:
    registry = load_capability_registry()

    class FailingModel:
        def with_structured_output(self, schema, *, method):  # noqa: ANN001
            raise RuntimeError("response_schema.properties.verdict.enum bad")

    def model_factory(profile: ModelProfile):  # noqa: ANN001
        return FailingModel()

    with pytest.raises(ProjectPlanReviewerError) as error:
        run_project_plan_reviewer(
            brief_markdown="# Brief",
            production_plan=make_production_plan(),
            capability_registry=registry,
            model_factory=model_factory,
        )

    assert "response_schema.properties.verdict" in str(error.value)


def test_project_plan_reviewer_input_includes_plan_and_registry() -> None:
    registry = load_capability_registry()

    prompt = build_project_plan_reviewer_input(
        brief_markdown="# Brief",
        production_plan=make_production_plan(),
        capability_registry=registry,
    )

    assert "# Brief" in prompt
    assert "Moon Orchard" in prompt
    assert "project_plan_reviewer" in prompt
