from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    ProjectBriefDocumentState,
    ProjectStage,
    ProjectState,
    utc_now,
)
from game_studio.services.brief_markdown import render_project_brief
from tests.project_fixtures import make_project_brief_creator_result


def make_project(
    status: BriefAnalysisStatus = BriefAnalysisStatus.ACCEPTED,
) -> ProjectState:
    now = utc_now()
    result = make_project_brief_creator_result(status)
    return ProjectState(
        project_id="prj_" + "a" * 32,
        title=result.title,
        directory_name="Moon_Orchard",
        original_user_request="A computer game about moon farming.",
        user_feedback=[],
        current_stage=ProjectStage.BRIEF_DRAFT,
        project_brief=ProjectBriefDocumentState(
            analysis_status=status,
            approval_status=BriefApprovalStatus.DRAFT,
            created_at=now,
            updated_at=now,
        ),
        current_project_brief_result=result,
        revision_attempts=1,
        created_at=now,
        updated_at=now,
    )


def test_markdown_renders_expected_sections() -> None:
    markdown = render_project_brief(make_project())

    assert markdown.startswith("---")
    assert 'document_type: "project_brief"' in markdown
    assert 'analysis_status: "accepted"' in markdown
    assert 'approval_status: "draft"' in markdown
    assert 'generating_agent: "project_brief_creator"' in markdown
    assert "# Moon Orchard" in markdown
    assert "## Concept" in markdown
    assert "## Intended player experience" in markdown
    assert "## Core requirements" in markdown
    assert "## Constraints" in markdown
    assert "## Open questions" in markdown
    assert "## Recommendations" in markdown
    assert "## Status" in markdown


def test_statuses_render_clearly() -> None:
    accepted = render_project_brief(make_project(BriefAnalysisStatus.ACCEPTED))
    clarification = render_project_brief(
        make_project(BriefAnalysisStatus.NEEDS_CLARIFICATION)
    )
    rejected = render_project_brief(make_project(BriefAnalysisStatus.REJECTED))

    assert "**accepted**" in accepted
    assert "**needs_clarification**" in clarification
    assert "**rejected**" in rejected


def test_user_content_does_not_control_output_path() -> None:
    result = make_project_brief_creator_result(title="../escape\n# heading")
    project = make_project().model_copy(
        update={"title": result.title, "current_project_brief_result": result}
    )

    markdown = render_project_brief(project)

    assert "# ../escape # heading" in markdown


def test_empty_lists_render_placeholder() -> None:
    result = make_project_brief_creator_result().model_copy(
        update={
            "detected_requirements": [],
            "detected_constraints": [],
            "open_questions": [],
            "recommendations": [],
        }
    )
    project = make_project().model_copy(update={"current_project_brief_result": result})

    markdown = render_project_brief(project)

    assert markdown.count("- None") == 4


def test_approved_frontmatter_updates_from_metadata() -> None:
    now = utc_now()
    project = make_project().model_copy(
        update={
            "current_stage": ProjectStage.BRIEF_APPROVED,
            "project_brief": ProjectBriefDocumentState(
                analysis_status=BriefAnalysisStatus.ACCEPTED,
                approval_status=BriefApprovalStatus.APPROVED,
                created_at=now,
                updated_at=now,
                approved_at=now,
            ),
        }
    )

    markdown = render_project_brief(project)

    assert 'approval_status: "approved"' in markdown
    assert "approved:" in markdown
