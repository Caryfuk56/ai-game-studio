import pytest

from game_studio.domain.director import WorkTaskSpec
from game_studio.services.project_storage import read_project_document
from game_studio.services.work_task_outputs import (
    WorkTaskOutputError,
    persist_expected_output,
    validate_expected_outputs,
)
from tests.test_director_service import create_production_ready_project


def make_work_task(output: str) -> WorkTaskSpec:
    return WorkTaskSpec(
        id="WT-004",
        title="Prepare implementation tasks",
        source_task_id="T04",
        assigned_capability="task_planner",
        goal="Create implementation tasks.",
        summary="Convert design documents into coding tasks.",
        instructions=["Write the expected artifact."],
        required_inputs=["production-plan.json", "game-design.md"],
        expected_outputs=[output],
        acceptance_criteria=["Tasks have acceptance criteria."],
        constraints=["Weekend MVP scope."],
        estimated_complexity="small",
        estimated_effort=3,
        warnings=[],
    )


def test_json_output_is_supported_and_normalized(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    work_task = make_work_task("implementation-tasks.json")

    validate_expected_outputs(work_task)
    files = persist_expected_output(
        project,
        work_task,
        '{"tasks":[{"id":"C01","title":"Implement movement"}]}',
    )

    assert files == ["implementation-tasks.json"]
    assert '"tasks": [' in read_project_document(
        project,
        "studio/implementation-tasks.json",
    )


def test_invalid_json_output_is_rejected(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)

    with pytest.raises(WorkTaskOutputError, match="valid JSON"):
        persist_expected_output(
            project,
            make_work_task("implementation-tasks.json"),
            "not json",
        )


def test_unsupported_output_extension_is_rejected() -> None:
    with pytest.raises(WorkTaskOutputError, match="Markdown or JSON"):
        validate_expected_outputs(make_work_task("playable-game-build.txt"))
