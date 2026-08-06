"""Streamlit entry point for Agent Game Studio."""

import streamlit as st

from game_studio.ui.new_project_page import render_new_project_page
from game_studio.ui.project_workspace_page import render_project_workspace_page
from game_studio.ui.projects_page import render_projects_page
from game_studio.ui.settings_page import render_settings_page


def main() -> None:
    """Route between Streamlit pages."""
    st.set_page_config(page_title="Agent Game Studio")

    current_page = st.navigation(
        [
            st.Page(render_new_project_page, title="New Project"),
            st.Page(render_projects_page, title="Projects"),
            st.Page(render_settings_page, title="Settings"),
            st.Page(
                render_project_workspace_page,
                title="Project Workspace",
                visibility="hidden",
            ),
        ]
    )
    current_page.run()


main()
