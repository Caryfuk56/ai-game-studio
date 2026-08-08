"""Streamlit New Project page."""

import streamlit as st

from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    MessageType,
    ProjectWorkflowResult,
)
from game_studio.services.project_workflow import (
    approve_project_brief,
    revise_project_brief,
    start_project_brief,
)
from game_studio.ui.project_workspace_page import render_project_workspace_page
from game_studio.ui.session import (
    clear_last_project_result,
    get_last_project_result,
    refresh_project_navigation_cache,
    set_last_project_result,
    set_open_project_id,
    set_pending_project_redirect_id,
)


def render_new_project_page() -> None:
    """Render the project intake and brief iteration page."""
    st.title("New Project")
    st.subheader("Describe the game you want to create")

    with st.form("new_project_form"):
        project_name = st.text_input(
            "Project name",
            placeholder="Classic Two-Player Pong",
        )
        initial_request = st.text_area(
            "Game idea",
            height=180,
            placeholder="A cozy puzzle game about...",
        )
        submitted = st.form_submit_button("Create project")

    if submitted:
        with st.spinner("The Project Brief Creator is reviewing the request..."):
            result = start_project_brief(project_name, initial_request)
            if result.success and result.project is not None:
                clear_last_project_result()
                set_open_project_id(result.project.project_id)
                refresh_project_navigation_cache()
                set_pending_project_redirect_id(result.project.project_id)
                st.rerun()
            set_last_project_result(result)

    result = get_last_project_result()
    if isinstance(result, ProjectWorkflowResult):
        _render_result(result)


def _render_result(result: ProjectWorkflowResult) -> None:
    _render_messages(result)
    if result.project is None:
        return

    st.divider()
    st.caption(f"Stage: {result.project.current_stage.value}")
    if result.brief_markdown:
        st.markdown(result.brief_markdown)

    creator_result = result.project.current_project_brief_result
    if creator_result is not None:
        st.write(f"Analysis: {creator_result.status.value}")
        st.write(f"Approval: {result.project.project_brief.approval_status.value}")
        if creator_result.recommendations:
            st.subheader("Recommendations")
            for recommendation in creator_result.recommendations:
                st.write(f"- {recommendation}")
        if creator_result.open_questions:
            st.subheader("Open questions")
            for question in creator_result.open_questions:
                st.write(f"- {question}")

    if result.project.project_brief.approval_status is BriefApprovalStatus.APPROVED:
        st.success("Project Brief approved.")
        if st.button("Open project workspace"):
            set_open_project_id(result.project.project_id)
            render_project_workspace_page()
        if st.button("Send to Director"):
            st.info("Director workflow is not implemented in this milestone.")
    elif creator_result and creator_result.status is BriefAnalysisStatus.ACCEPTED:
        if st.button("Accept"):
            updated = approve_project_brief(result.project.project_id)
            set_last_project_result(updated)
            if updated.success:
                refresh_project_navigation_cache()
            st.rerun()
        st.button("Send to Director", disabled=True)
    elif (
        creator_result
        and creator_result.status is BriefAnalysisStatus.NEEDS_CLARIFICATION
    ):
        feedback = st.text_area("Add clarification", key="brief_clarification_feedback")
        if st.button("Submit clarification"):
            with st.spinner("The Project Brief Creator is updating the brief..."):
                updated = revise_project_brief(result.project.project_id, feedback)
                set_last_project_result(updated)
                if updated.success:
                    refresh_project_navigation_cache()
                st.rerun()
        st.button("Accept", disabled=True)
        st.button("Send to Director", disabled=True)
    elif creator_result and creator_result.status is BriefAnalysisStatus.REJECTED:
        st.warning("Revise the request above and submit again.")


def _render_messages(result: ProjectWorkflowResult) -> None:
    for message in result.messages:
        if message.type is MessageType.ERROR:
            st.error(message.text)
        elif message.type is MessageType.WARNING:
            st.warning(message.text)
        elif message.type is MessageType.SUCCESS:
            st.success(message.text)
        else:
            st.info(message.text)
