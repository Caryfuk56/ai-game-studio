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
