from game_studio.domain.director import (
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskRegistry,
    WorkTaskRegistryEntry,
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


def make_active_state(
    status: DirectorWorkflowStatus = DirectorWorkflowStatus.WAITING_FOR_WORK,
    *,
    paused: bool = False,
) -> ExecutionState:
    return ExecutionState(
        project_id="prj_" + "a" * 32,
        production_plan_version=1,
        workflow_status=status,
        active_work_task_id="WT-001",
        paused=paused,
    )


def make_registry_entry(
    status: RuntimeTaskStatus = RuntimeTaskStatus.READY,
) -> WorkTaskRegistryEntry:
    return WorkTaskRegistryEntry(
        id="WT-001",
        source_task_id="T01",
        assigned_capability="game_designer",
        status=status,
        task_file="studio/work-tasks/WT-001-define-core-gameplay.json",
    )


def make_registry(*entries: WorkTaskRegistryEntry) -> WorkTaskRegistry:
    return WorkTaskRegistry(tasks=list(entries))


def test_work_task_execution_button_allowed_for_active_ready_task() -> None:
    assert (
        project_workspace_page._work_task_execution_block_reason(
            make_active_state(),
            make_registry_entry(),
        )
        is None
    )


def test_work_task_execution_button_blocked_when_paused() -> None:
    assert "paused" in project_workspace_page._work_task_execution_block_reason(
        make_active_state(paused=True),
        make_registry_entry(),
    )


def test_work_task_execution_button_blocked_after_human_review_required() -> None:
    assert (
        project_workspace_page._work_task_execution_block_reason(
            make_active_state(DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW),
            make_registry_entry(RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW),
        )
        == "Work task is waiting_for_human_review."
    )


def test_work_task_rerun_allowed_for_completed_task() -> None:
    state = ExecutionState(
        project_id="prj_" + "a" * 32,
        production_plan_version=1,
        workflow_status=DirectorWorkflowStatus.BLOCKED,
    )

    assert (
        project_workspace_page._work_task_rerun_block_reason(
            state,
            make_registry(make_registry_entry(RuntimeTaskStatus.COMPLETED)),
            make_registry_entry(RuntimeTaskStatus.COMPLETED),
        )
        is None
    )


def test_work_task_rerun_allowed_when_same_completed_task_is_still_active() -> None:
    state = make_active_state()

    assert (
        project_workspace_page._work_task_rerun_block_reason(
            state,
            make_registry(make_registry_entry(RuntimeTaskStatus.COMPLETED)),
            make_registry_entry(RuntimeTaskStatus.COMPLETED),
        )
        is None
    )


def test_work_task_rerun_blocked_when_task_not_completed() -> None:
    state = ExecutionState(
        project_id="prj_" + "a" * 32,
        production_plan_version=1,
        workflow_status=DirectorWorkflowStatus.WAITING_FOR_WORK,
    )

    assert (
        project_workspace_page._work_task_rerun_block_reason(
            state,
            make_registry(make_registry_entry(RuntimeTaskStatus.READY)),
            make_registry_entry(RuntimeTaskStatus.READY),
        )
        == "Only completed work tasks can be rerun."
    )


def test_work_task_rerun_allowed_when_another_task_is_only_ready() -> None:
    state = make_active_state().model_copy(update={"active_work_task_id": "WT-002"})
    completed = make_registry_entry(RuntimeTaskStatus.COMPLETED)
    active_ready = make_registry_entry(RuntimeTaskStatus.READY).model_copy(
        update={"id": "WT-002", "source_task_id": "T02"}
    )

    assert (
        project_workspace_page._work_task_rerun_block_reason(
            state,
            make_registry(completed, active_ready),
            completed,
        )
        is None
    )


def test_work_task_rerun_blocked_when_another_task_is_running() -> None:
    state = make_active_state().model_copy(update={"active_work_task_id": "WT-002"})
    completed = make_registry_entry(RuntimeTaskStatus.COMPLETED)
    active_running = make_registry_entry(RuntimeTaskStatus.IN_PROGRESS).model_copy(
        update={"id": "WT-002", "source_task_id": "T02"}
    )

    assert (
        project_workspace_page._work_task_rerun_block_reason(
            state,
            make_registry(completed, active_running),
            completed,
        )
        == "A different work task is currently running."
    )


def test_document_options_include_generated_outputs(monkeypatch) -> None:  # noqa: ANN001
    registry = WorkTaskRegistry(
        tasks=[
            make_registry_entry(RuntimeTaskStatus.COMPLETED).model_copy(
                update={
                    "output_files": [
                        "game-design.md",
                        "implementation-tasks.json",
                        "reference-image/reference-image.png",
                        "reference-image/reference-image.json",
                        "repository/index.html",
                        "repository/style.css",
                        "repository/game.js",
                        "repository/README.md",
                        "notes.txt",
                    ]
                }
            )
        ]
    )
    monkeypatch.setattr(
        project_workspace_page,
        "read_work_task_registry",
        lambda project: registry,
    )
    monkeypatch.setattr(
        project_workspace_page,
        "project_binary_exists",
        lambda project, path: path == "studio/reference-image/reference-image.png",
    )

    options = project_workspace_page._document_options(
        object(),
        production_plan_json="{}",
    )

    assert options["Project brief"] == ("project_brief", None)
    assert options["Production plan"] == ("production_plan", None)
    assert options["game-design.md"] == ("markdown", "studio/game-design.md")
    assert options["implementation-tasks.json"] == (
        "json",
        "studio/implementation-tasks.json",
    )
    assert options["Reference image"] == (
        "image",
        "studio/reference-image/reference-image.png",
    )
    assert options["reference-image/reference-image.png"] == (
        "image",
        "studio/reference-image/reference-image.png",
    )
    assert options["reference-image/reference-image.json"] == (
        "json",
        "studio/reference-image/reference-image.json",
    )
    assert options["repository/index.html"] == ("code", "repository/index.html")
    assert options["repository/style.css"] == ("code", "repository/style.css")
    assert options["repository/game.js"] == ("code", "repository/game.js")
    assert options["repository/README.md"] == ("markdown", "repository/README.md")
    assert "notes.txt" not in options
