from game_studio.domain.director import DirectorResult, DirectorWorkflowStatus
from game_studio.domain.production_plan import (
    PlanReviewResult,
    PlanReviewVerdict,
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanReviewStatus,
)
from game_studio.services.asset_production_debug import (
    insert_asset_production_before_code_generation,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.project_storage import (
    read_production_plan_json,
    write_production_plan_json,
    write_project_binary,
    write_project_document,
)
from tests.test_director_service import create_production_ready_project
from tests.test_production_plan_models import make_visual_reference_to_code_plan


def prepare_debug_project(monkeypatch, tmp_path):  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_visual_reference_to_code_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    write_production_plan_json(project, document.model_dump_json(indent=2))
    write_project_document(project, "studio/game-design.md", "# Game")
    write_project_document(project, "studio/visual-design.md", "# Visual")
    write_project_document(project, "studio/visual-reference.json", "{}")
    write_project_document(project, "studio/implementation-tasks.json", "{}")
    write_project_binary(project, "studio/visual-reference.png", b"\x89PNG\r\nref")
    return project


def test_debug_insertion_adds_asset_task_before_code(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_debug_project(monkeypatch, tmp_path)
    director_calls = []

    def fake_director(project_id, **kwargs):  # noqa: ANN001
        director_calls.append((project_id, kwargs["capability_registry"]))
        return DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            project_id=project_id,
            messages=[],
        )

    monkeypatch.setattr(
        "game_studio.services.asset_production_debug.start_director_cycle",
        fake_director,
    )

    result = insert_asset_production_before_code_generation(
        project.project_id,
        capability_registry=load_capability_registry(),
    )

    document = ProductionPlanDocument.model_validate_json(
        read_production_plan_json(project)
    )
    asset_task = next(
        task
        for task in document.plan.tasks
        if "asset_production_workflow" in task.recommended_capabilities
    )
    code_task = next(
        task
        for task in document.plan.tasks
        if "code_workflow" in task.recommended_capabilities
    )
    assert result.success is True
    assert director_calls[0][0] == project.project_id
    assert document.version == 2
    assert asset_task.id in code_task.blocked_by
    assert "asset-manifest.json" in code_task.required_inputs


def test_debug_insertion_rejects_after_game_generation_started(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_debug_project(monkeypatch, tmp_path)
    write_project_document(project, "studio/playable-game-build.md", "# Build")

    result = insert_asset_production_before_code_generation(
        project.project_id,
        capability_registry=load_capability_registry(),
    )

    assert result.success is False
    assert "already started" in result.messages[0].text
