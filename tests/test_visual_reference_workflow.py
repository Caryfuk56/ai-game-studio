from pathlib import Path

from game_studio.domain.director import (
    DirectorResult,
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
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
from game_studio.domain.visual_reference import (
    GraphicPromptResult,
    GraphicQaResult,
    GraphicQaVerdict,
    ImageGenerationResult,
    VisualAssetRequirementDecision,
    VisualReferenceStatus,
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
    write_execution_state,
)
from game_studio.services.project_storage import (
    read_project_document,
    write_production_plan_json,
    write_project_document,
)
from game_studio.services.visual_reference_workflow import (
    approve_visual_reference_candidate,
    read_visual_reference_state,
    start_visual_reference_workflow,
)
from tests.test_director_service import (
    create_production_ready_project,
    fake_work_task,
    make_summary,
)


def make_visual_reference_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a small puzzle game with a visual style reference.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Visual reference approved",
                description="The visual reference is available for implementation.",
                acceptance_criteria=["visual-reference.png exists."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Define visual direction",
                description="Create the visual design document.",
                recommended_capabilities=["art_director"],
                required_inputs=["project-brief.md"],
                outputs=["visual-design.md"],
                acceptance_criteria=["The visual direction is documented."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Create visual reference",
                description="Generate and approve one visual reference image.",
                recommended_capabilities=["visual_reference_workflow"],
                required_inputs=["project-brief.md", "visual-design.md"],
                outputs=["visual-reference.png", "visual-reference.json"],
                acceptance_criteria=["The visual reference is approved."],
                blocked_by=["T01"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[],
    )


def prepare_visual_reference_task(monkeypatch, tmp_path):  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_visual_reference_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    write_production_plan_json(project, document.model_dump_json(indent=2))
    write_project_document(
        project,
        "studio/visual-design.md",
        "# Visual Design\n\nUse a cozy moonlit orchard style reference.",
    )
    write_execution_state(
        project,
        ExecutionState(
            project_id=project.project_id,
            production_plan_version=document.version,
            workflow_status=DirectorWorkflowStatus.IDLE,
            task_statuses={
                "T01": RuntimeTaskStatus.COMPLETED,
                "T02": RuntimeTaskStatus.READY,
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
        summary="The image matches the visual direction.",
        findings=[],
        requested_corrections=[],
    )


def changes_qa() -> GraphicQaResult:
    return GraphicQaResult(
        verdict=GraphicQaVerdict.CHANGES_REQUESTED,
        summary="The image is too dark.",
        findings=[
            {
                "severity": "major",
                "message": "The image does not read as cozy.",
                "suggested_correction": "Make it warmer.",
            }
        ],
        requested_corrections=["Make it warmer."],
    )


def test_visual_reference_workflow_persists_approved_png(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_visual_reference_task(monkeypatch, tmp_path)
    generated_requests = []

    result = start_visual_reference_workflow(
        project.project_id,
        "WT-001",
        requirement_decider=lambda brief, visual: VisualAssetRequirementDecision(
            required=True,
            reason="A generated style reference is requested.",
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Cozy moonlit orchard pixel art.",
            aspect_ratio="1:1",
            image_size="1K",
        ),
        image_generator=lambda request: (
            generated_requests.append(request)
            or ImageGenerationResult(
                image_bytes=b"\x89PNG\r\nvisual",
                model_id=request.model_id,
            )
        ),
        graphic_qa=lambda context, prompt, image, mime: approved_qa(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    project_path = Path(tmp_path) / project.directory_name
    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    visual_state = read_visual_reference_state(project)
    assert result.success is True
    assert len(generated_requests) == 1
    assert (
        (project_path / "studio" / "visual-reference.png")
        .read_bytes()
        .startswith(b"\x89PNG")
    )
    assert (
        (project_path / "studio" / "reference-image" / "reference-image.png")
        .read_bytes()
        .startswith(b"\x89PNG")
    )
    assert (project_path / "studio" / "visual-reference.json").is_file()
    assert (
        project_path / "studio" / "reference-image" / "reference-image.json"
    ).is_file()
    assert (
        project_path / "studio" / "visual-reference-candidates" / "attempt-01.png"
    ).is_file()
    assert registry.tasks[0].status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[0].output_files == [
        "visual-reference.png",
        "visual-reference.json",
        "reference-image/reference-image.png",
        "reference-image/reference-image.json",
    ]
    assert state is not None
    assert state.task_statuses["T02"] is RuntimeTaskStatus.COMPLETED
    assert visual_state.status is VisualReferenceStatus.APPROVED
    assert "Cozy moonlit orchard" in read_project_document(
        project,
        "studio/visual-reference.json",
    )
    assert "reference-image/reference-image.png" in read_project_document(
        project,
        "studio/reference-image/reference-image.json",
    )


def test_visual_reference_not_required_completes_without_candidate(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_visual_reference_task(monkeypatch, tmp_path)
    calls = []

    result = start_visual_reference_workflow(
        project.project_id,
        "WT-001",
        requirement_decider=lambda brief, visual: VisualAssetRequirementDecision(
            required=False,
            reason="Canvas primitives are enough.",
        ),
        image_generator=lambda request: calls.append(request),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    visual_state = read_visual_reference_state(project)
    assert result.success is True
    assert calls == []
    assert visual_state.status is VisualReferenceStatus.NOT_REQUIRED
    assert not (
        Path(tmp_path)
        / project.directory_name
        / "studio"
        / "visual-reference-candidates"
    ).exists()


def test_visual_reference_retries_and_enters_human_fallback(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_visual_reference_task(monkeypatch, tmp_path)
    attempts = []

    result = start_visual_reference_workflow(
        project.project_id,
        "WT-001",
        requirement_decider=lambda brief, visual: VisualAssetRequirementDecision(
            required=True,
            reason="A generated style reference is requested.",
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Cozy moonlit orchard pixel art.",
            aspect_ratio="1:1",
            image_size="1K",
        ),
        image_generator=lambda request: (
            attempts.append(request)
            or ImageGenerationResult(
                image_bytes=b"\x89PNG\r\nvisual",
                model_id=request.model_id,
            )
        ),
        graphic_qa=lambda context, prompt, image, mime: changes_qa(),
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    visual_state = read_visual_reference_state(project)
    assert result.success is False
    assert result.status is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    assert len(attempts) == 3
    assert registry.tasks[0].status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
    assert state is not None
    assert state.active_work_task_id == "WT-001"
    assert visual_state.status is VisualReferenceStatus.WAITING_FOR_HUMAN_REVIEW
    assert visual_state.latest_candidate_path == (
        "studio/visual-reference-candidates/attempt-03.png"
    )


def test_human_approval_promotes_latest_candidate(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_visual_reference_task(monkeypatch, tmp_path)
    start_visual_reference_workflow(
        project.project_id,
        "WT-001",
        requirement_decider=lambda brief, visual: VisualAssetRequirementDecision(
            required=True,
            reason="A generated style reference is requested.",
        ),
        prompt_writer=lambda task, context, image_model: GraphicPromptResult(
            prompt="Cozy moonlit orchard pixel art.",
            aspect_ratio="1:1",
            image_size="1K",
        ),
        image_generator=lambda request: ImageGenerationResult(
            image_bytes=b"\x89PNG\r\ncandidate",
            model_id=request.model_id,
        ),
        graphic_qa=lambda context, prompt, image, mime: changes_qa(),
    )

    result = approve_visual_reference_candidate(
        project.project_id,
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    approved_path = (
        Path(tmp_path) / project.directory_name / "studio" / "visual-reference.png"
    )
    preview_path = (
        Path(tmp_path)
        / project.directory_name
        / "studio"
        / "reference-image"
        / "reference-image.png"
    )
    registry = read_work_task_registry(project)
    assert result.success is True
    assert approved_path.read_bytes().startswith(b"\x89PNG")
    assert preview_path.read_bytes().startswith(b"\x89PNG")
    assert registry.tasks[0].status is RuntimeTaskStatus.COMPLETED
    assert "reference-image/reference-image.png" in registry.tasks[0].output_files
