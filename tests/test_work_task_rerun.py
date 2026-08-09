from game_studio.domain.director import (
    CapabilityExecutionArtifactResult,
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
    WorkTaskRegistryEntry,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
    write_work_task_registry,
)
from game_studio.services.work_task_execution import execute_work_task
from game_studio.services.work_task_rerun import prepare_work_task_rerun
from tests.test_work_task_execution import (
    approved_review,
    prepare_active_work_task,
)


def prepare_completed_work_task(monkeypatch, tmp_path):  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (
            CapabilityExecutionArtifactResult(
                artifact_markdown="# Game Design\n\nReady.",
                summary="Created game design.",
                warnings=[],
            )
        ),
        reviewer=lambda work_task, capability, context, artifact: approved_review(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )
    assert result.success is True
    return project


def test_prepare_work_task_rerun_makes_completed_task_active(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_completed_work_task(monkeypatch, tmp_path)

    result = prepare_work_task_rerun(project.project_id, "WT-001")

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is True
    assert registry.tasks[0].status is RuntimeTaskStatus.READY
    assert registry.tasks[0].review_attempts == 0
    assert registry.tasks[0].output_files == []
    assert state is not None
    assert state.workflow_status is DirectorWorkflowStatus.WAITING_FOR_WORK
    assert state.active_work_task_id == "WT-001"
    assert state.task_statuses["T01"] is RuntimeTaskStatus.IN_PROGRESS


def test_prepare_work_task_rerun_rejects_active_work_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)

    result = prepare_work_task_rerun(project.project_id, "WT-001")

    assert result.success is False
    assert "Only completed work tasks can be rerun" in result.messages[0].text


def test_prepare_work_task_rerun_allows_same_completed_active_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_completed_work_task(monkeypatch, tmp_path)
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=1,
            workflow_status=DirectorWorkflowStatus.BLOCKED,
            task_statuses={"T01": RuntimeTaskStatus.COMPLETED},
            selected_task_id="T01",
            active_work_task_id="WT-001",
        ),
    )

    result = prepare_work_task_rerun(project.project_id, "WT-001")

    state = read_execution_state(project)
    assert result.success is True
    assert state is not None
    assert state.active_work_task_id == "WT-001"
    assert state.task_statuses["T01"] is RuntimeTaskStatus.IN_PROGRESS


def test_prepare_work_task_rerun_allows_different_ready_active_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_completed_work_task(monkeypatch, tmp_path)
    registry = read_work_task_registry(project)
    ready_entry = WorkTaskRegistryEntry(
        id="WT-002",
        source_task_id="T02",
        assigned_capability="art_director",
        status=RuntimeTaskStatus.READY,
        task_file="studio/work-tasks/WT-002-visual-design.json",
    )
    write_work_task_registry(
        project,
        registry.model_copy(update={"tasks": [*registry.tasks, ready_entry]}),
    )
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=1,
            workflow_status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            task_statuses={
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.IN_PROGRESS,
            },
            selected_task_id="T02",
            active_work_task_id="WT-002",
        ),
    )

    result = prepare_work_task_rerun(project.project_id, "WT-001")

    state = read_execution_state(project)
    assert result.success is True
    assert state is not None
    assert state.active_work_task_id == "WT-001"
    assert state.task_statuses["T01"] is RuntimeTaskStatus.IN_PROGRESS
    assert state.task_statuses["T02"] is RuntimeTaskStatus.READY


def test_prepare_work_task_rerun_rejects_different_running_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_completed_work_task(monkeypatch, tmp_path)
    registry = read_work_task_registry(project)
    running_entry = WorkTaskRegistryEntry(
        id="WT-002",
        source_task_id="T02",
        assigned_capability="art_director",
        status=RuntimeTaskStatus.IN_PROGRESS,
        task_file="studio/work-tasks/WT-002-visual-design.json",
    )
    write_work_task_registry(
        project,
        registry.model_copy(update={"tasks": [*registry.tasks, running_entry]}),
    )
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=1,
            workflow_status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            task_statuses={
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.IN_PROGRESS,
            },
            selected_task_id="T02",
            active_work_task_id="WT-002",
        ),
    )

    result = prepare_work_task_rerun(project.project_id, "WT-001")

    assert result.success is False
    assert "currently running" in result.messages[0].text


def test_rerun_work_task_prepares_then_dispatches(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_completed_work_task(monkeypatch, tmp_path)
    calls = []

    def fake_execute_active(project_id, work_task_id, **kwargs):  # noqa: ANN001
        state = read_execution_state(project)
        calls.append((project_id, work_task_id, state.active_work_task_id))
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
            messages=[],
        )

    monkeypatch.setattr(
        "game_studio.services.work_task_dispatch.execute_active_work_task",
        fake_execute_active,
    )
    from game_studio.services.work_task_dispatch import rerun_work_task

    result = rerun_work_task(project.project_id, "WT-001")

    assert result.success is True
    assert calls == [(project.project_id, "WT-001", "WT-001")]
