from game_studio.domain.director import (
    DirectorWorkflowStatus,
    ExecutionState,
)
from game_studio.services.project_storage import ProjectStorageError
from game_studio.ui import project_workspace_page


def test_start_production_allowed_without_director_state(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(
        project_workspace_page,
        "read_execution_state",
        lambda project: None,
    )

    assert project_workspace_page._director_start_block_reason(object()) is None


def test_start_production_blocked_when_work_task_is_active(monkeypatch) -> None:  # noqa: ANN001
    state = ExecutionState(
        project_id="prj_" + "a" * 32,
        production_plan_version=1,
        workflow_status=DirectorWorkflowStatus.WAITING_FOR_WORK,
        active_work_task_id="WT-001",
    )
    monkeypatch.setattr(
        project_workspace_page,
        "read_execution_state",
        lambda project: state,
    )

    assert (
        project_workspace_page._director_start_block_reason(object())
        == "A work task is already active."
    )


def test_start_production_blocked_when_director_is_paused(monkeypatch) -> None:  # noqa: ANN001
    state = ExecutionState(
        project_id="prj_" + "a" * 32,
        production_plan_version=1,
        workflow_status=DirectorWorkflowStatus.PAUSED,
        paused=True,
    )
    monkeypatch.setattr(
        project_workspace_page,
        "read_execution_state",
        lambda project: state,
    )

    assert "paused" in project_workspace_page._director_start_block_reason(object())


def test_start_production_blocked_when_director_state_cannot_be_read(
    monkeypatch,
) -> None:
    def raise_storage_error(project):  # noqa: ANN001
        raise ProjectStorageError("bad state")

    monkeypatch.setattr(
        project_workspace_page,
        "read_execution_state",
        raise_storage_error,
    )

    assert (
        project_workspace_page._director_start_block_reason(object())
        == "Director state could not be read."
    )
