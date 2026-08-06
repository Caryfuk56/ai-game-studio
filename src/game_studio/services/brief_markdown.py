"""Deterministic Markdown rendering for project briefs."""

from game_studio.domain.project import DirectorBriefResult


def render_project_brief(result: DirectorBriefResult) -> str:
    """Render a Director result to the project brief Markdown document."""
    sections = [
        f"# {_clean_line(result.title)}",
        "## Concept",
        _clean_block(result.concept_summary),
        "## Intended player experience",
        _clean_block(result.intended_player_experience),
        "## Core requirements",
        _render_list(result.detected_requirements),
        "## Constraints",
        _render_list(result.detected_constraints),
        "## Open questions",
        _render_list(result.open_questions),
        "## Recommendations",
        _render_list(result.recommendations),
        "## Status",
        f"**{result.status.value}**",
        _clean_block(result.status_reason),
    ]
    return "\n\n".join(sections).strip() + "\n"


def _render_list(items: list[str]) -> str:
    if not items:
        return "- None"
    return "\n".join(f"- {_clean_line(item)}" for item in items)


def _clean_line(value: str) -> str:
    return " ".join(value.replace("\r", " ").replace("\n", " ").split())


def _clean_block(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()
