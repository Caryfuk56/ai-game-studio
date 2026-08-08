"""Deterministic Markdown rendering for project briefs."""

from game_studio.domain.project import ProjectState


def render_project_brief(project: ProjectState) -> str:
    """Render a Project Brief document from authoritative project state."""
    result = project.current_project_brief_result
    if result is None:
        raise ValueError("Project Brief result is required for Markdown rendering.")
    sections = [
        _render_frontmatter(project),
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


def _render_frontmatter(project: ProjectState) -> str:
    brief = project.project_brief
    metadata = {
        "document_type": brief.document_type.value,
        "version": str(brief.version),
        "analysis_status": brief.analysis_status.value,
        "approval_status": brief.approval_status.value,
        "created": brief.created_at.isoformat(),
        "updated": brief.updated_at.isoformat(),
        "generating_agent": brief.generating_agent,
        "project_id": project.project_id,
        "project_title": project.title,
        "revision_attempts": str(project.revision_attempts),
    }
    if brief.approved_at is not None:
        metadata["approved"] = brief.approved_at.isoformat()
    lines = ["---"]
    lines.extend(
        f"{key}: {_quote_frontmatter(value)}" for key, value in metadata.items()
    )
    lines.append("---")
    return "\n".join(lines)


def _render_list(items: list[str]) -> str:
    if not items:
        return "- None"
    return "\n".join(f"- {_clean_line(item)}" for item in items)


def _clean_line(value: str) -> str:
    return " ".join(value.replace("\r", " ").replace("\n", " ").split())


def _clean_block(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def _quote_frontmatter(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
