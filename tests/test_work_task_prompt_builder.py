from pathlib import Path

import pytest

from game_studio.domain.director import ContextSummary, WorkTaskSpec
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.project_storage import write_project_document
from game_studio.services.prompts import load_capability_prompt
from game_studio.services.work_task_prompt_builder import (
    WorkTaskPromptBuilderError,
    prepare_execution_context,
)
from tests.test_director_service import create_production_ready_project


def make_work_task(required_inputs: list[str]) -> WorkTaskSpec:
    return WorkTaskSpec(
        id="WT-001",
        title="Define core gameplay",
        source_task_id="T01",
        assigned_capability="game_designer",
        goal="Create the gameplay design.",
        summary="Write the gameplay rules.",
        instructions=["Use the approved project context."],
        required_inputs=required_inputs,
        expected_outputs=["game-design.md"],
        acceptance_criteria=["Win condition is defined."],
        constraints=["Keep scope small."],
        estimated_complexity="small",
        estimated_effort=3,
        warnings=[],
    )


def make_summary(artifact_name: str) -> ContextSummary:
    return ContextSummary(
        concise_summary="Large context was summarized.",
        preserved_requirements=["Keep the puzzle loop."],
        preserved_constraints=["Weekend MVP scope."],
        referenced_artifacts=[artifact_name],
        warnings=[],
    )


def test_prompt_builder_loads_exact_required_inputs_without_summary(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    capability = load_capability_registry().require("game_designer")
    calls = []

    context = prepare_execution_context(
        project=project,
        work_task=make_work_task(["project-brief.md"]),
        capability=capability,
        summarizer=lambda selected, task: calls.append((selected, task)),
    )

    assert calls == []
    assert context.used_summary is False
    assert [artifact.name for artifact in context.selected_context.artifacts] == [
        "project-brief.md"
    ]
    assert "Artifact: project-brief.md" in context.context_text
    assert str(Path(tmp_path)) not in context.context_text


def test_prompt_builder_fails_before_summary_when_required_input_is_missing(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    capability = load_capability_registry().require("game_designer")
    calls = []

    with pytest.raises(WorkTaskPromptBuilderError, match="missing.md"):
        prepare_execution_context(
            project=project,
            work_task=make_work_task(["missing.md"]),
            capability=capability,
            summarizer=lambda selected, task: calls.append((selected, task)),
        )

    assert calls == []


def test_prompt_builder_summarizes_only_above_threshold(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    capability = load_capability_registry().require("game_designer")
    write_project_document(project, "studio/large.md", "x" * 12100)
    calls = []

    def fake_summarizer(selected, task):  # noqa: ANN001
        calls.append((selected, task))
        return make_summary("large.md")

    context = prepare_execution_context(
        project=project,
        work_task=make_work_task(["large.md"]),
        capability=capability,
        threshold_chars=12000,
        summarizer=fake_summarizer,
    )

    assert len(calls) == 1
    assert context.used_summary is True
    assert "Large context was summarized." in context.context_text


def test_capability_prompt_loading_rejects_unsafe_or_missing_paths() -> None:
    assert "game designer" in load_capability_prompt("design/game_designer.md").lower()
    with pytest.raises(ValueError):
        load_capability_prompt("../project_brief_creator.md")
    with pytest.raises(FileNotFoundError):
        load_capability_prompt("design/not-real.md")
