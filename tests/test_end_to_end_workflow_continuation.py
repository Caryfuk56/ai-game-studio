import json

from game_studio.domain.director import (
    CapabilityExecutionArtifactResult,
    ContextSummary,
    RuntimeTaskStatus,
    WorkTaskReviewResult,
    WorkTaskReviewVerdict,
    WorkTaskSpec,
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
)
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.code_workflow import start_code_workflow
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
)
from game_studio.services.project_storage import (
    project_binary_exists,
    read_project_document,
    write_production_plan_json,
)
from game_studio.services.qa_workflow import start_qa_workflow
from game_studio.services.visual_reference_workflow import (
    start_visual_reference_workflow,
)
from game_studio.services.work_task_execution import execute_work_task
from tests.test_director_service import create_production_ready_project


def make_full_chain_plan() -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a playable and tested game.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Production complete",
                description="Design, reference, implementation and QA are complete.",
                acceptance_criteria=["QA artifacts exist."],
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
                description="Create visual reference image if needed.",
                recommended_capabilities=["visual_reference_workflow"],
                required_inputs=[
                    "project-brief.md",
                    "game-design.md",
                    "visual-design.md",
                ],
                outputs=["visual-reference.png", "visual-reference.json"],
                acceptance_criteria=["Visual reference workflow completes."],
                blocked_by=["T02"],
                blocks=["T04"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T04",
                name="Prepare implementation tasks",
                description="Create implementation-tasks.json.",
                recommended_capabilities=["task_planner"],
                required_inputs=[
                    "production-plan.json",
                    "game-design.md",
                    "visual-design.md",
                    "visual-reference.png",
                    "visual-reference.json",
                ],
                outputs=["implementation-tasks.json"],
                acceptance_criteria=["Implementation tasks exist."],
                blocked_by=["T03"],
                blocks=["T05"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T05",
                name="Build playable game",
                description="Create deterministic repository scaffold.",
                recommended_capabilities=["code_workflow"],
                required_inputs=[
                    "implementation-tasks.json",
                    "game-design.md",
                    "visual-design.md",
                    "visual-reference.png",
                ],
                outputs=["playable-game-build.md"],
                acceptance_criteria=["Playable build summary exists."],
                blocked_by=["T04"],
                blocks=["T06"],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
            ProductionTask(
                id="T06",
                name="Run QA",
                description="Run deterministic QA checks.",
                recommended_capabilities=["qa_workflow"],
                required_inputs=["playable-game-build.md", "implementation-tasks.json"],
                outputs=["qa-results.json", "qa-artifacts.md"],
                acceptance_criteria=["QA results exist."],
                blocked_by=["T05"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[],
    )


def test_offline_workflow_continues_through_visual_reference_code_and_qa(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    document = ProductionPlanDocument(
        review_status=ProductionPlanReviewStatus.APPROVED,
        approval_status=ProductionPlanApprovalStatus.APPROVED,
        plan=make_full_chain_plan(),
        review=PlanReviewResult(
            verdict=PlanReviewVerdict.APPROVED,
            summary="Ready.",
            findings=[],
            requested_changes=[],
        ),
    )
    write_production_plan_json(project, document.model_dump_json(indent=2))
    registry = load_capability_registry()

    first = _director(project.project_id)
    assert first.success is True

    unsupported_messages = []
    for _ in range(8):
        state = read_execution_state(project)
        if state is None or state.active_work_task_id is None:
            break
        work_registry = read_work_task_registry(project)
        active_entry = next(
            task for task in work_registry.tasks if task.id == state.active_work_task_id
        )
        if active_entry.assigned_capability in {
            "game_designer",
            "art_director",
            "task_planner",
        }:
            result = execute_work_task(
                project.project_id,
                active_entry.id,
                capability_registry=registry,
                agent_runner=_fake_agent_runner,
                reviewer=lambda work_task, capability, context, artifact: (
                    WorkTaskReviewResult(
                        verdict=WorkTaskReviewVerdict.APPROVED,
                        summary="Approved.",
                        findings=[],
                        requested_corrections=[],
                    )
                ),
                director_runner=_director,
            )
        elif active_entry.assigned_capability == "visual_reference_workflow":
            result = start_visual_reference_workflow(
                project.project_id,
                active_entry.id,
                capability_registry=registry,
                requirement_decider=lambda brief, visual: (
                    VisualAssetRequirementDecision(
                        required=True,
                        reason="Visual design requests a reference.",
                    )
                ),
                prompt_writer=lambda task, context, image_model: GraphicPromptResult(
                    prompt="Cozy moonlit orchard arcade game reference.",
                    aspect_ratio="1:1",
                    image_size="1K",
                ),
                image_generator=lambda request: ImageGenerationResult(
                    image_bytes=b"\x89PNG\r\nfake",
                    model_id=request.model_id,
                ),
                graphic_qa=lambda context, prompt, image, mime: GraphicQaResult(
                    verdict=GraphicQaVerdict.APPROVED,
                    summary="Reference is useful.",
                    findings=[],
                    requested_corrections=[],
                ),
                director_runner=_director,
            )
        elif active_entry.assigned_capability == "code_workflow":
            result = start_code_workflow(
                project.project_id,
                active_entry.id,
                capability_registry=registry,
                director_runner=_director,
            )
        elif active_entry.assigned_capability == "qa_workflow":
            result = start_qa_workflow(
                project.project_id,
                active_entry.id,
                capability_registry=registry,
                director_runner=_director,
            )
        else:
            unsupported_messages.append(active_entry.assigned_capability)
            break
        assert "not supported by the work-task dispatcher" not in " ".join(
            message.text for message in result.messages
        )

    final_registry = read_work_task_registry(project)
    final_state = read_execution_state(project)
    assert final_state is not None
    assert final_state.task_statuses["T06"] is RuntimeTaskStatus.COMPLETED
    assert project_binary_exists(project, "studio/visual-reference.png")
    assert read_project_document(project, "studio/implementation-tasks.json")
    assert read_project_document(project, "studio/playable-game-build.md")
    assert '"status": "passed"' in read_project_document(
        project,
        "studio/qa-results.json",
    )
    assert [task.assigned_capability for task in final_registry.tasks] == [
        "game_designer",
        "art_director",
        "visual_reference_workflow",
        "task_planner",
        "code_workflow",
        "qa_workflow",
    ]
    assert unsupported_messages == []


def _director(project_id: str):
    return start_director_cycle(
        project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: ContextSummary(
            concise_summary=f"Prepare {task.name}.",
            preserved_requirements=[],
            preserved_constraints=[],
            referenced_artifacts=task.required_inputs,
            warnings=[],
        ),
        task_writer=_fake_work_task,
    )


def _fake_work_task(
    work_task_id: str,
    task: ProductionTask,
    summary: ContextSummary,
    capability,
) -> WorkTaskSpec:  # noqa: ANN001
    return WorkTaskSpec(
        id=work_task_id,
        title=task.name,
        source_task_id=task.id,
        assigned_capability=capability.name,
        goal="Execute the selected production task.",
        summary=summary.concise_summary,
        instructions=["Create the expected output."],
        required_inputs=task.required_inputs,
        expected_outputs=task.outputs,
        acceptance_criteria=task.acceptance_criteria,
        constraints=["Remain deterministic for test execution."],
        estimated_complexity="small",
        estimated_effort=2,
        warnings=[],
    )


def _fake_agent_runner(prompt, capability, work_task):  # noqa: ANN001
    output_name = work_task.expected_outputs[0]
    if output_name == "game-design.md":
        artifact = "# Game Design\n\nCollect moon fruit to win."
    elif output_name == "visual-design.md":
        artifact = "# Visual Design\n\nUse a generated visual reference."
    elif output_name == "implementation-tasks.json":
        artifact = json.dumps(
            {
                "tasks": [
                    {
                        "id": "C01",
                        "title": "Build movement and scoring",
                        "acceptance_criteria": ["Player can score."],
                    }
                ]
            }
        )
    else:
        artifact = f"# {output_name}\n\nGenerated."
    return CapabilityExecutionArtifactResult(
        artifact_markdown=artifact,
        summary=f"Created {output_name}.",
        warnings=[],
    )
