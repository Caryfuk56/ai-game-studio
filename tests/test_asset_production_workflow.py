from pathlib import Path

import game_studio.services.asset_production_workflow as asset_workflow
from game_studio.domain.director import (
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskExecutionResult,
)
from game_studio.domain.production_plan import (
    PlanReviewResult,
    PlanReviewVerdict,
    ProductionMilestone,
    ProductionPlan,
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
    ProductionPlanProject,
    ProductionPlanReviewStatus,
    ProductionTask,
    ProductionTaskStatus,
)
from game_studio.domain.visual_assets import AssetManifest, AssetTask, AssetTaskStatus
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaResult,
    GraphicQaVerdict,
    ImageGenerationResult,
)
from game_studio.services import messenger
from game_studio.services.asset_production_workflow import (
    approve_asset_candidate,
    read_asset_manifest,
    start_asset_production_workflow,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
)
from game_studio.services.project_storage import (
    read_project_binary,
    write_production_plan_json,
    write_project_binary,
    write_project_document,
)
from tests.test_director_service import (
    create_production_ready_project,
    fake_work_task,
    make_summary,
)


def make_asset_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a puzzle game with generated assets.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Assets ready",
                description="Generated visual assets are ready.",
                acceptance_criteria=["asset-manifest.json exists."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Define game design",
                description="Create game-design.md.",
                recommended_capabilities=["game_designer"],
                required_inputs=["project-brief.md"],
                outputs=["game-design.md"],
                acceptance_criteria=["Game design exists."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Define visual direction",
                description="Create visual-design.md.",
                recommended_capabilities=["art_director"],
                required_inputs=["project-brief.md", "game-design.md"],
                outputs=["visual-design.md"],
                acceptance_criteria=["Visual design exists."],
                blocked_by=["T01"],
                blocks=["T03"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T03",
                name="Create visual reference",
                description="Create visual-reference.png.",
                recommended_capabilities=["visual_reference_workflow"],
                required_inputs=["project-brief.md", "visual-design.md"],
                outputs=["visual-reference.png", "visual-reference.json"],
                acceptance_criteria=["Visual reference exists."],
                blocked_by=["T02"],
                blocks=["T04"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T04",
                name="Produce visual assets",
                description="Create individual generated assets.",
                recommended_capabilities=["asset_production_workflow"],
                required_inputs=[
                    "project-brief.md",
                    "visual-design.md",
                    "game-design.md",
                ],
                outputs=["asset-manifest.json"],
                acceptance_criteria=["Assets are approved."],
                blocked_by=["T03"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[],
    )


def prepare_asset_task(monkeypatch, tmp_path):  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_asset_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    write_production_plan_json(project, document.model_dump_json(indent=2))
    write_project_document(project, "studio/game-design.md", "# Game Design")
    write_project_document(project, "studio/visual-design.md", "# Visual Design")
    write_project_document(project, "studio/visual-reference.json", "{}")
    write_project_binary(project, "studio/visual-reference.png", b"\x89PNG\r\nref")
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=document.version,
            workflow_status=DirectorWorkflowStatus.IDLE,
            task_statuses={
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.COMPLETED,
                "T03": RuntimeTaskStatus.COMPLETED,
                "T04": RuntimeTaskStatus.READY,
            },
        ),
    )
    started = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )
    assert started.success is True
    return started.project


def approved_qa() -> GraphicQaResult:
    return GraphicQaResult(
        verdict=GraphicQaVerdict.APPROVED,
        summary="Asset is correct.",
        findings=[],
        requested_corrections=[],
    )


def changes_qa() -> GraphicQaResult:
    return GraphicQaResult(
        verdict=GraphicQaVerdict.CHANGES_REQUESTED,
        summary="Asset needs changes.",
        findings=[
            {
                "severity": "major",
                "message": "Wrong silhouette.",
                "suggested_correction": "Make the key clearer.",
            }
        ],
        requested_corrections=["Make the key clearer."],
    )


def make_manifest(project_id: str = "prj_test") -> AssetManifest:
    return AssetManifest(
        project_id=project_id,
        work_task_id="WT-001",
        source_task_id="T04",
        assets=[
            AssetTask(
                id="ASSET-001",
                name="Brass Key",
                type="icon",
                description="Antique brass key.",
                purpose="Inventory icon.",
                output_path="repository/public/assets/icons/brass-key.png",
                requirements=["Transparent background"],
                reference_required=True,
            )
        ],
    )


def make_two_asset_manifest(project_id: str = "prj_test") -> AssetManifest:
    manifest = make_manifest(project_id)
    return manifest.model_copy(
        update={
            "assets": [
                *manifest.assets,
                AssetTask(
                    id="ASSET-002",
                    name="Silver Crest",
                    type="icon",
                    description="Silver crest icon.",
                    purpose="Inventory icon.",
                    output_path="repository/public/assets/icons/silver-crest.png",
                    requirements=["Transparent background"],
                    reference_required=True,
                ),
            ]
        }
    )


def test_asset_production_persists_approved_repository_asset(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_asset_task(monkeypatch, tmp_path)
    requests = []

    result = start_asset_production_workflow(
        project.project_id,
        "WT-001",
        asset_task_creator=lambda visual, game, metadata, brief: make_manifest(
            project.project_id
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Brass key icon.",
            intended_use="game_asset",
        ),
        image_generator=lambda request: (
            requests.append(request)
            or ImageGenerationResult(
                image_bytes=b"\x89PNG\r\nasset",
                model_id=request.model_id,
            )
        ),
        graphic_qa=lambda context, prompt, image, mime, ref, ref_mime: approved_qa(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    project_path = Path(tmp_path) / project.directory_name
    manifest = read_asset_manifest(project)
    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is True
    assert requests[0].reference_image_bytes == b"\x89PNG\r\nref"
    assert requests[0].reference_required is True
    assert read_project_binary(
        project,
        "repository/public/assets/icons/brass-key.png",
    ).startswith(b"\x89PNG")
    assert (project_path / "studio" / "asset-manifest.json").is_file()
    assert manifest.assets[0].status is AssetTaskStatus.COMPLETED
    assert registry.tasks[0].output_files == [
        "asset-manifest.json",
        "repository/public/assets/icons/brass-key.png",
    ]
    assert state is not None
    assert state.task_statuses["T03"] is RuntimeTaskStatus.COMPLETED


def test_asset_production_enters_human_review_after_retry_limit(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_asset_task(monkeypatch, tmp_path)

    result = start_asset_production_workflow(
        project.project_id,
        "WT-001",
        asset_task_creator=lambda visual, game, metadata, brief: make_manifest(
            project.project_id
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Brass key icon.",
            intended_use="game_asset",
        ),
        image_generator=lambda request: ImageGenerationResult(
            image_bytes=b"\x89PNG\r\nasset",
            model_id=request.model_id,
        ),
        graphic_qa=lambda context, prompt, image, mime, ref, ref_mime: changes_qa(),
    )

    manifest = read_asset_manifest(project)
    registry = read_work_task_registry(project)
    assert result.status is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    assert manifest.assets[0].attempts == 3
    assert manifest.assets[0].status is AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW
    assert registry.tasks[0].status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW


def test_human_approval_promotes_asset_candidate(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_asset_task(monkeypatch, tmp_path)
    start_asset_production_workflow(
        project.project_id,
        "WT-001",
        asset_task_creator=lambda visual, game, metadata, brief: make_manifest(
            project.project_id
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Brass key icon.",
            intended_use="game_asset",
        ),
        image_generator=lambda request: ImageGenerationResult(
            image_bytes=b"\x89PNG\r\nasset",
            model_id=request.model_id,
        ),
        graphic_qa=lambda context, prompt, image, mime, ref, ref_mime: changes_qa(),
    )

    result = approve_asset_candidate(
        project.project_id,
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    manifest = read_asset_manifest(project)
    assert result.success is True
    assert manifest.assets[0].approval_source == "human"
    assert read_project_binary(
        project,
        "repository/public/assets/icons/brass-key.png",
    ).startswith(b"\x89PNG")


def test_human_approval_preserves_message_when_continuing_to_next_asset(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_asset_task(monkeypatch, tmp_path)
    start_asset_production_workflow(
        project.project_id,
        "WT-001",
        asset_task_creator=lambda visual, game, metadata, brief: (
            make_two_asset_manifest(project.project_id)
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Brass key icon.",
            intended_use="game_asset",
        ),
        image_generator=lambda request: ImageGenerationResult(
            image_bytes=b"\x89PNG\r\nasset",
            model_id=request.model_id,
        ),
        graphic_qa=lambda context, prompt, image, mime, ref, ref_mime: changes_qa(),
    )

    def continue_workflow(*args, **kwargs) -> WorkTaskExecutionResult:  # noqa: ANN002, ANN003
        return WorkTaskExecutionResult(
            success=True,
            status=DirectorWorkflowStatus.WAITING_FOR_WORK,
            project_id=project.project_id,
            messages=[messenger.progress("Continuing with next asset.")],
        )

    monkeypatch.setattr(
        asset_workflow,
        "start_asset_production_workflow",
        continue_workflow,
    )

    result = approve_asset_candidate(project.project_id)

    assert result.success is True
    assert [message.text for message in result.messages] == [
        "Human approved ASSET-001: Brass Key.",
        "Continuing with next asset.",
    ]
