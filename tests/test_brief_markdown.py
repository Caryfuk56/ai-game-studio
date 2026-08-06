from game_studio.domain.project import BriefStatus
from game_studio.services.brief_markdown import render_project_brief
from tests.project_fixtures import make_director_result


def test_markdown_renders_expected_sections() -> None:
    markdown = render_project_brief(make_director_result())

    assert markdown.startswith("# Moon Orchard")
    assert "## Concept" in markdown
    assert "## Intended player experience" in markdown
    assert "## Core requirements" in markdown
    assert "## Constraints" in markdown
    assert "## Open questions" in markdown
    assert "## Recommendations" in markdown
    assert "## Status" in markdown


def test_statuses_render_clearly() -> None:
    accepted = render_project_brief(make_director_result(BriefStatus.ACCEPTED))
    clarification = render_project_brief(
        make_director_result(BriefStatus.NEEDS_CLARIFICATION)
    )
    rejected = render_project_brief(make_director_result(BriefStatus.REJECTED))

    assert "**accepted**" in accepted
    assert "**needs_clarification**" in clarification
    assert "**rejected**" in rejected


def test_user_content_does_not_control_output_path() -> None:
    result = make_director_result(title="../escape\n# heading")

    markdown = render_project_brief(result)

    assert markdown.startswith("# ../escape # heading")


def test_empty_lists_render_placeholder() -> None:
    result = make_director_result().model_copy(
        update={
            "detected_requirements": [],
            "detected_constraints": [],
            "open_questions": [],
            "recommendations": [],
        }
    )

    markdown = render_project_brief(result)

    assert markdown.count("- None") == 4
