"""Streamlit Projects page."""

import streamlit as st

from game_studio.services.project_workflow import list_projects
from game_studio.ui.project_workspace_page import render_project_workspace_page
from game_studio.ui.session import get_open_project_id, set_open_project_id


def render_projects_page() -> None:
    """Render the project registry list."""
    if get_open_project_id() is not None:
        render_project_workspace_page()
        return

    st.title("Projects")
    result = list_projects()

    for message in result.messages:
        st.warning(message.text)

    if not result.entries:
        st.info("No projects exist yet.")
        return

    for entry in sorted(result.entries, key=lambda item: item.updated_at, reverse=True):
        with st.container(border=True):
            st.subheader(entry.title)
            st.write(f"Status: {entry.status.value}")
            st.write(f"Updated: {entry.updated_at.isoformat()}")
            if st.button("Open project", key=f"open_{entry.project_id}"):
                set_open_project_id(entry.project_id)
                st.rerun()
