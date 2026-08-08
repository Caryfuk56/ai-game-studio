"""Streamlit entry point for Agent Game Studio."""

import streamlit as st

from game_studio.ui.new_project_page import render_new_project_page
from game_studio.ui.project_workspace_page import render_project_workspace_page
from game_studio.ui.projects_page import render_projects_page
from game_studio.ui.session import (
    clear_pending_project_redirect_id,
    get_active_project_page_id,
    get_project_navigation_cache,
    set_open_project_id,
)
from game_studio.ui.settings_page import render_settings_page


def main() -> None:
    """Route between Streamlit pages."""
    st.set_page_config(page_title="Agent Game Studio")
    active_project_id = get_active_project_page_id()
    project_navigation = get_project_navigation_cache()
    has_project_redirect = any(
        project.project_id == active_project_id for project in project_navigation
    )
    project_pages = [
        st.Page(
            _project_page(project.project_id),
            title=project.label,
            url_path=f"project-{project.project_id}",
            default=project.project_id == active_project_id,
        )
        for project in project_navigation
    ]

    current_page = st.navigation(
        [
            st.Page(
                render_new_project_page,
                title="New Project",
                default=not has_project_redirect,
            ),
            st.Page(render_projects_page, title="Projects"),
            *project_pages,
            st.Page(render_settings_page, title="Settings"),
            st.Page(
                render_project_workspace_page,
                title="Project Workspace",
                visibility="hidden",
            ),
        ]
    )
    current_page.run()


def _project_page(project_id: str):
    def render() -> None:
        set_open_project_id(project_id)
        clear_pending_project_redirect_id()
        render_project_workspace_page()

    return render


main()
