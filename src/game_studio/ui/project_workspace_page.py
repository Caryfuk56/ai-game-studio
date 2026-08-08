"""Streamlit project workspace page."""

import streamlit as st

from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    MessageType,
)
from game_studio.services.project_workflow import (
    approve_project_brief,
    open_project,
    revise_project_brief,
)
from game_studio.ui.session import get_open_project_id, refresh_project_navigation_cache


def render_project_workspace_page() -> None:
    """Render the selected project workspace."""
    project_id = get_open_project_id()
    if project_id is None:
        st.title("Project Workspace")
        st.info("Open a project from the Projects page.")
        return

    result = open_project(project_id)
    if not result.success or result.project is None:
        st.title("Project Workspace")
        for message in result.messages:
            st.error(message.text)
        return

    project = result.project
    st.title(f"Project: {project.title}")
    st.caption(f"Stage: {project.current_stage.value}")
    st.write(f"Analysis: {project.project_brief.analysis_status.value}")
    st.write(f"Approval: {project.project_brief.approval_status.value}")

    document, messages = st.columns([1, 3])
    with document:
        st.subheader("Documents")
        st.radio("Document", ["Project brief"], label_visibility="collapsed")
    with messages:
        st.subheader("Selected document")
        st.markdown(result.brief_markdown or "_Project brief not found._")

    st.divider()
    st.subheader("Command / feedback")
    if project.project_brief.approval_status is BriefApprovalStatus.APPROVED:
        st.caption("Brief revision is not available for approved documents.")
        if st.button("Send to Director"):
            st.info("Director workflow is not implemented in this milestone.")
    elif project.project_brief.analysis_status is BriefAnalysisStatus.ACCEPTED:
        if st.button("Accept"):
            updated = approve_project_brief(project.project_id)
            for message in updated.messages:
                _render_message(message)
            if updated.success:
                refresh_project_navigation_cache()
            st.rerun()
        st.button("Send to Director", disabled=True)
    elif (
        project.project_brief.analysis_status is BriefAnalysisStatus.NEEDS_CLARIFICATION
    ):
        feedback = st.text_area("Brief revision feedback")
        if st.button("Submit"):
            updated = revise_project_brief(project.project_id, feedback)
            for message in updated.messages:
                _render_message(message)
            if updated.success:
                refresh_project_navigation_cache()
            st.rerun()
        st.button("Accept", disabled=True)
        st.button("Send to Director", disabled=True)
    else:
        st.caption("Brief revision is not available for the current project status.")
        st.button("Accept", disabled=True)
        st.button("Send to Director", disabled=True)

    st.divider()
    st.subheader("Messages")
    for message in project.messages:
        _render_message(message)


def _render_message(message) -> None:  # noqa: ANN001
    if message.type is MessageType.ERROR:
        st.error(message.text)
    elif message.type is MessageType.WARNING:
        st.warning(message.text)
    elif message.type is MessageType.SUCCESS:
        st.success(message.text)
    else:
        st.info(message.text)
