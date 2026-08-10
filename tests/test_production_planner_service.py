import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.production_planner import (
    PRODUCTION_PLAN_LLM_SCHEMA,
    ProductionPlannerError,
    build_project_planner_input,
    run_project_planner,
)
from tests.project_fixtures import make_production_plan
from tests.test_production_plan_models import (
    make_visual_design_plan,
    make_visual_reference_consumer_plan,
    make_visual_reference_to_code_plan,
)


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


def test_project_planner_uses_reasoning_model_profile() -> None:
    registry = load_capability_registry()
    used_profiles = []
    used_schemas = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        model = FakeModel(make_production_plan().model_dump())
        original = model.with_structured_output

        def with_structured_output(schema, *, method):  # noqa: ANN001
            used_schemas.append(schema)
            return original(schema, method=method)

        model.with_structured_output = with_structured_output
        return model

    plan = run_project_planner(
        brief_markdown="# Brief",
        capability_registry=registry,
        model_factory=model_factory,
    )

    assert plan.project.title == "Moon Orchard"
    assert used_profiles == [ModelProfile.REASONING]
    assert used_schemas == [PRODUCTION_PLAN_LLM_SCHEMA]


def test_project_planner_rejects_unavailable_capability() -> None:
    registry = load_capability_registry()

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(make_production_plan("imaginary_agent").model_dump())

    with pytest.raises(ProductionPlannerError):
        run_project_planner(
            brief_markdown="# Brief",
            capability_registry=registry,
            model_factory=model_factory,
        )


def test_project_planner_accepts_missing_optional_risks() -> None:
    registry = load_capability_registry()
    response = make_production_plan().model_dump()
    response.pop("risks")

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(response)

    plan = run_project_planner(
        brief_markdown="# Brief",
        capability_registry=registry,
        model_factory=model_factory,
    )

    assert plan.risks == []


def test_project_planner_adds_visual_reference_workflow_after_visual_design() -> None:
    registry = load_capability_registry()

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(make_visual_design_plan().model_dump())

    plan = run_project_planner(
        brief_markdown="# Brief",
        capability_registry=registry,
        model_factory=model_factory,
    )

    visual_reference_tasks = [
        task
        for task in plan.tasks
        if "visual_reference_workflow" in task.recommended_capabilities
    ]
    assert len(visual_reference_tasks) == 1
    assert visual_reference_tasks[0].blocked_by == ["T02"]


def test_project_planner_repairs_missing_visual_reference_producer() -> None:
    registry = load_capability_registry()

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(make_visual_reference_consumer_plan().model_dump())

    plan = run_project_planner(
        brief_markdown="# Brief",
        capability_registry=registry,
        model_factory=model_factory,
    )

    visual_task = next(
        task
        for task in plan.tasks
        if "visual_reference_workflow" in task.recommended_capabilities
    )
    consumer = next(task for task in plan.tasks if task.id == "T03")
    assert visual_task.id in consumer.blocked_by
    assert consumer.id in visual_task.blocks


def test_project_planner_adds_asset_production_before_code_workflow() -> None:
    registry = load_capability_registry()

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(make_visual_reference_to_code_plan().model_dump())

    plan = run_project_planner(
        brief_markdown="# Brief",
        capability_registry=registry,
        model_factory=model_factory,
    )

    asset_task = next(
        task
        for task in plan.tasks
        if "asset_production_workflow" in task.recommended_capabilities
    )
    code_task = next(
        task for task in plan.tasks if "code_workflow" in task.recommended_capabilities
    )
    assert asset_task.id in code_task.blocked_by
    assert "asset-manifest.json" in code_task.required_inputs


def test_project_planner_validation_error_includes_detail() -> None:
    registry = load_capability_registry()
    response = make_production_plan().model_dump()
    response["tasks"][1]["required_inputs"] = ["project-plan.md"]

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(response)

    with pytest.raises(ProductionPlannerError) as error:
        run_project_planner(
            brief_markdown="# Brief",
            capability_registry=registry,
            model_factory=model_factory,
        )

    assert "project-plan.md" in str(error.value)
    assert "What happened:" in str(error.value)
    assert "Fix:" in str(error.value)


def test_project_planner_rejects_project_repository_input_readably() -> None:
    registry = load_capability_registry()
    response = make_production_plan().model_dump()
    response["tasks"][1]["required_inputs"] = ["project repository"]

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(response)

    with pytest.raises(ProductionPlannerError) as error:
        run_project_planner(
            brief_markdown="# Brief",
            capability_registry=registry,
            model_factory=model_factory,
        )

    message = str(error.value)
    assert "project repository" in message
    assert "Director cannot read" in message
    assert "implementation-tasks.json" in message


def test_project_planner_provider_not_found_is_controlled() -> None:
    registry = load_capability_registry()

    class FailingModel:
        def with_structured_output(self, schema, *, method):  # noqa: ANN001
            raise RuntimeError("404 NOT_FOUND: model is not found")

    def model_factory(profile: ModelProfile):  # noqa: ANN001
        return FailingModel()

    with pytest.raises(ProductionPlannerError) as error:
        run_project_planner(
            brief_markdown="# Brief",
            capability_registry=registry,
            model_factory=model_factory,
        )

    assert "model is unavailable" in str(error.value)


def test_project_planner_provider_error_includes_sanitized_detail() -> None:
    registry = load_capability_registry()

    class FailingModel:
        def with_structured_output(self, schema, *, method):  # noqa: ANN001
            raise RuntimeError("response_schema.properties.tasks.items.pattern bad")

    def model_factory(profile: ModelProfile):  # noqa: ANN001
        return FailingModel()

    with pytest.raises(ProductionPlannerError) as error:
        run_project_planner(
            brief_markdown="# Brief",
            capability_registry=registry,
            model_factory=model_factory,
        )

    assert "response_schema.properties.tasks" in str(error.value)


def test_project_planner_input_includes_brief_and_registry() -> None:
    registry = load_capability_registry()

    prompt = build_project_planner_input(
        brief_markdown="# Brief",
        capability_registry=registry,
        previous_plan=None,
        review_result=None,
    )

    assert "# Brief" in prompt
    assert "project_planner" in prompt
    assert "Do not use spaces in artifact names" in prompt
    assert "project repository" in prompt
