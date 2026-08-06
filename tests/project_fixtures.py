from game_studio.domain.project import BriefStatus, DirectorBriefResult


def make_director_result(
    status: BriefStatus = BriefStatus.ACCEPTED,
    title: str = "Moon Orchard",
) -> DirectorBriefResult:
    return DirectorBriefResult(
        title=title,
        concept_summary="A small puzzle game about growing moonlit fruit.",
        intended_player_experience="Calm planning with satisfying chain reactions.",
        detected_requirements=["Grid puzzles", "Harvest goals"],
        detected_constraints=["Weekend MVP scope"],
        open_questions=["Should puzzles be timed?"]
        if status is BriefStatus.NEEDS_CLARIFICATION
        else [],
        recommendations=["Keep the first build to one puzzle mode."],
        status=status,
        status_reason=f"Director status is {status.value}.",
    )
