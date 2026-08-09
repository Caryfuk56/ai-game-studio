import pytest

from game_studio.domain.director import ContextArtifact, SelectedTaskContext
from game_studio.domain.llm import ModelProfile
from game_studio.services.context_summarizer import (
    CONTEXT_SUMMARY_LLM_SCHEMA,
    ContextSummarizerError,
    run_context_summarizer,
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


def make_selected_context() -> SelectedTaskContext:
    return SelectedTaskContext(
        production_task_id="T01",
        production_task_name="Define core gameplay",
        assigned_capability="game_designer",
        capability_description="Creates game design.",
        project_brief_markdown="# Project Brief\n\nMake a puzzle game.",
        artifacts=[
            ContextArtifact(
                name="project-brief.md",
                path="studio/project-brief.md",
                content="# Project Brief\n\nMake a puzzle game.",
            )
        ],
    )


def test_context_summarizer_uses_cheap_model_profile() -> None:
    task = make_production_plan().tasks[0]
    used_profiles = []
    used_schemas = []

    def model_factory(profile: ModelProfile) -> FakeModel:
        used_profiles.append(profile)
        model = FakeModel(
            {
                "concise_summary": "Use the approved brief to define gameplay.",
                "preserved_requirements": ["Grid puzzles"],
                "preserved_constraints": ["Weekend MVP scope"],
                "referenced_artifacts": ["project-brief.md"],
                "warnings": [],
            }
        )
        original = model.with_structured_output

        def with_structured_output(schema, *, method):  # noqa: ANN001
            used_schemas.append(schema)
            return original(schema, method=method)

        model.with_structured_output = with_structured_output
        return model

    summary = run_context_summarizer(
        selected_context=make_selected_context(),
        production_task=task,
        model_factory=model_factory,
    )

    assert summary.concise_summary.startswith("Use the approved brief")
    assert used_profiles == [ModelProfile.CHEAP]
    assert used_schemas == [CONTEXT_SUMMARY_LLM_SCHEMA]


def test_context_summarizer_rejects_missing_required_artifact_reference() -> None:
    task = make_production_plan().tasks[0]

    def model_factory(profile: ModelProfile) -> FakeModel:
        return FakeModel(
            {
                "concise_summary": "Summary",
                "preserved_requirements": [],
                "preserved_constraints": [],
                "referenced_artifacts": [],
                "warnings": [],
            }
        )

    with pytest.raises(ContextSummarizerError):
        run_context_summarizer(
            selected_context=make_selected_context(),
            production_task=task,
            model_factory=model_factory,
        )
