"""Streamlit New Project page."""

import streamlit as st

from game_studio.domain.project import BriefStatus, MessageType, ProjectWorkflowResult
from game_studio.services.project_workflow import (
    revise_project_brief,
    start_project_brief,
)
from game_studio.ui.project_workspace_page import render_project_workspace_page
from game_studio.ui.session import (
    get_last_project_result,
    set_last_project_result,
    set_open_project_id,
)


def render_new_project_page() -> None:
    """Render the project intake and brief iteration page."""
    st.title("New Project")
    st.subheader("Describe the game you want to create")

    initial_request = st.text_area(
        "Game idea",
        height=180,
        placeholder="A cozy puzzle game about...",
    )
    if st.button("Submit game idea"):
        with st.spinner("The Director is reviewing the request..."):
            result = start_project_brief(initial_request)
            set_last_project_result(result)

    result = get_last_project_result()
    if isinstance(result, ProjectWorkflowResult):
        _render_result(result)


def _render_result(result: ProjectWorkflowResult) -> None:
    _render_messages(result)
    if result.project is None:
        return

    st.divider()
    st.caption(f"Status: {result.project.project_status.value}")
    if result.brief_markdown:
        st.markdown(result.brief_markdown)

    director_result = result.project.current_director_result
    if director_result is not None:
        if director_result.recommendations:
            st.subheader("Director recommendations")
            for recommendation in director_result.recommendations:
                st.write(f"- {recommendation}")
        if director_result.open_questions:
            st.subheader("Open questions")
            for question in director_result.open_questions:
                st.write(f"- {question}")

    if result.project.brief_status is BriefStatus.ACCEPTED:
        st.success("Project brief approved.")
        if st.button("Open project workspace"):
            set_open_project_id(result.project.project_id)
            render_project_workspace_page()
    elif result.project.brief_status is BriefStatus.NEEDS_CLARIFICATION:
        feedback = st.text_area("Add clarification", key="brief_clarification_feedback")
        if st.button("Submit clarification"):
            with st.spinner("The Director is updating the brief..."):
                updated = revise_project_brief(result.project.project_id, feedback)
                set_last_project_result(updated)
                st.rerun()
    elif result.project.brief_status is BriefStatus.REJECTED:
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
