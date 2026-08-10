from game_studio.domain.director import (
    DirectorWorkflowStatus,
    WorkTaskExecutionResult,
)
from game_studio.services.work_task_dispatch import execute_active_work_task
from tests.test_visual_reference_workflow import (
    prepare_visual_reference_task,
)


def test_dispatch_routes_visual_reference_workflow(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    project = prepare_visual_reference_task(monkeypatch, tmp_path)
    calls = []

    def fake_visual_executor(project_id, work_task_id, **kwargs):  # noqa: ANN001
        calls.append((project_id, work_task_id, kwargs["capability_registry"]))
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
        )

    monkeypatch.setattr(
        "game_studio.services.work_task_dispatch.start_visual_reference_workflow",
        fake_visual_executor,
    )

    result = execute_active_work_task(project.project_id, "WT-001")

    assert result.success is True
    assert calls[0][0] == project.project_id
    assert calls[0][1] == "WT-001"
    assert calls[0][2].require("visual_reference_workflow").name == (
        "visual_reference_workflow"
    )


def test_dispatch_routes_asset_production_workflow(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    from tests.test_asset_production_workflow import prepare_asset_task

    project = prepare_asset_task(monkeypatch, tmp_path)
    calls = []

    def fake_asset_executor(project_id, work_task_id, **kwargs):  # noqa: ANN001
        calls.append((project_id, work_task_id, kwargs["capability_registry"]))
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.COMPLETED,
            project_id=project_id,
        )

    monkeypatch.setattr(
        "game_studio.services.work_task_dispatch.start_asset_production_workflow",
        fake_asset_executor,
    )

    result = execute_active_work_task(project.project_id, "WT-001")

    assert result.success is True
    assert calls[0][0] == project.project_id
    assert calls[0][1] == "WT-001"
    assert calls[0][2].require("asset_production_workflow").name == (
        "asset_production_workflow"
    )
