from game_studio.domain.production_plan import (
    PlanReviewResult,
    PlanReviewVerdict,
    ProductionMilestone,
    ProductionPlan,
    ProductionPlanProject,
    ProductionRisk,
    ProductionTask,
    ProductionTaskStatus,
)
from game_studio.domain.project import BriefAnalysisStatus, ProjectBriefCreatorResult


def make_project_brief_creator_result(
    status: BriefAnalysisStatus = BriefAnalysisStatus.ACCEPTED,
    title: str = "Moon Orchard",
) -> ProjectBriefCreatorResult:
    return ProjectBriefCreatorResult(
        title=title,
        concept_summary="A small puzzle game about growing moonlit fruit.",
        intended_player_experience="Calm planning with satisfying chain reactions.",
        detected_requirements=["Grid puzzles", "Harvest goals"],
        detected_constraints=["Weekend MVP scope"],
        open_questions=["Should puzzles be timed?"]
        if status is BriefAnalysisStatus.NEEDS_CLARIFICATION
        else [],
        recommendations=["Keep the first build to one puzzle mode."],
        status=status,
        status_reason=f"Project Brief Creator status is {status.value}.",
    )


def make_production_plan(
    capability: str = "game_designer",
) -> ProductionPlan:
    return ProductionPlan(
        project=ProductionPlanProject(
            title="Moon Orchard",
            summary="Create a small puzzle game about growing moonlit fruit.",
        ),
        milestones=[
            ProductionMilestone(
                id="M01",
                name="Game design approved",
                description="Core gameplay is defined.",
                acceptance_criteria=["Core loop is documented."],
                blocked_by=[],
                status=ProductionTaskStatus.PENDING,
            )
        ],
        tasks=[
            ProductionTask(
                id="T01",
                name="Define core gameplay",
                description="Create the detailed gameplay specification.",
                recommended_capabilities=[capability],
                required_inputs=["project-brief.md"],
                outputs=["game-design.md"],
                acceptance_criteria=["Win condition is defined."],
                blocked_by=[],
                blocks=["T02"],
                milestone="M01",
                status=ProductionTaskStatus.READY,
            ),
            ProductionTask(
                id="T02",
                name="Prepare implementation tasks",
                description=(
                    "Convert approved design artifacts into implementation tasks."
                ),
                recommended_capabilities=["task_planner"],
                required_inputs=[
                    "production-plan.json",
                    "game-design.md",
                ],
                outputs=["implementation-tasks.json"],
                acceptance_criteria=["Implementation tasks are small and ordered."],
                blocked_by=["T01"],
                blocks=[],
                milestone="M01",
                status=ProductionTaskStatus.PENDING,
            ),
        ],
        risks=[
            ProductionRisk(
                id="R01",
                description="The first playable version may exceed MVP scope.",
                severity="medium",
                mitigation="Keep the first version to one puzzle mode.",
            )
        ],
    )


def make_plan_review(
    verdict: PlanReviewVerdict = PlanReviewVerdict.APPROVED,
) -> PlanReviewResult:
    return PlanReviewResult(
        verdict=verdict,
        summary="The plan is ready for human approval.",
        findings=[],
        requested_changes=[],
    )
