import pytest

from game_studio.domain.director import ContextSummary
from game_studio.domain.llm import ModelProfile
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.task_writer import (
    WORK_TASK_LLM_SCHEMA,
    TaskWriterError,
    render_work_task_json,
    run_task_writer,
)
from tests.project_fixtures import make_production_plan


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


def make_summary() -> ContextSummary:
    return ContextSummary(
        concise_summary="Define the game using the approved brief.",
        preserved_requirements=["Grid puzzles"],
        preserved_constraints=["Weekend MVP scope"],
        referenced_artifacts=["project-brief.md"],
        warnings=[],
    )


def test_task_writer_uses_capability_model_profile_and_preserves_criteria() -> None:
    task = make_production_plan().tasks[0]
    capability = load_capability_registry().require("game_designer")
    used_profiles = []
    used_schemas = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        model = FakeModel(
            {
                "title": "Define core gameplay",
                "id": "WT-001",
                "source_task_id": task.id,
                "assigned_capability": capability.name,
                "goal": "Create the detailed gameplay specification.",
                "summary": "Create the detailed gameplay specification.",
                "instructions": ["Write the gameplay rules."],
                "required_inputs": task.required_inputs,
                "expected_outputs": task.outputs,
                "acceptance_criteria": task.acceptance_criteria,
                "constraints": ["Remain within approved MVP scope."],
                "estimated_complexity": "small",
                "estimated_effort": 3,
                "warnings": [],
            }
        )
        original = model.with_structured_output

        def with_structured_output(schema, *, method):  # noqa: ANN001
            used_schemas.append(schema)
            return original(schema, method=method)

        model.with_structured_output = with_structured_output
        return model

    spec = run_task_writer(
        work_task_id="WT-001",
        production_task=task,
        context_summary=make_summary(),
        capability=capability,
        model_factory=model_factory,
    )

    assert spec.acceptance_criteria == task.acceptance_criteria
    assert used_profiles == [ModelProfile.REASONING]
    assert used_schemas == [WORK_TASK_LLM_SCHEMA]


def test_task_writer_rejects_changed_acceptance_criteria() -> None:
    task = make_production_plan().tasks[0]
    capability = load_capability_registry().require("game_designer")

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(
            {
                "title": "Define core gameplay",
                "id": "WT-001",
                "source_task_id": task.id,
                "assigned_capability": capability.name,
                "goal": "Create the detailed gameplay specification.",
                "summary": "Create the detailed gameplay specification.",
                "instructions": ["Write the gameplay rules."],
                "required_inputs": task.required_inputs,
                "expected_outputs": task.outputs,
                "acceptance_criteria": ["Different criterion."],
                "constraints": ["Remain within approved MVP scope."],
                "estimated_complexity": "small",
                "estimated_effort": 3,
                "warnings": [],
            }
        )

    with pytest.raises(TaskWriterError):
        run_task_writer(
            work_task_id="WT-001",
            production_task=task,
            context_summary=make_summary(),
            capability=capability,
            model_factory=model_factory,
        )


def test_render_work_task_json_includes_prompt_fields() -> None:
    task = make_production_plan().tasks[0]
    capability = load_capability_registry().require("game_designer")
    spec = run_task_writer(
        work_task_id="WT-001",
        production_task=task,
        context_summary=make_summary(),
        capability=capability,
        model_factory=lambda profile: FakeModel(
            {
                "title": "Define core gameplay",
                "id": "WT-001",
                "source_task_id": task.id,
                "assigned_capability": capability.name,
                "goal": "Create the detailed gameplay specification.",
                "summary": "Create the detailed gameplay specification.",
                "instructions": ["Write the gameplay rules."],
                "required_inputs": task.required_inputs,
                "expected_outputs": task.outputs,
                "acceptance_criteria": task.acceptance_criteria,
                "constraints": ["Remain within approved MVP scope."],
                "estimated_complexity": "small",
                "estimated_effort": 3,
                "warnings": [],
            }
        ),
    )

    content = render_work_task_json(spec)

    assert '"id": "WT-001"' in content
    assert '"estimated_complexity": "small"' in content
    assert '"Win condition is defined."' in content
