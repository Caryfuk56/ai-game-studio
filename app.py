"""Streamlit entry point for Agent Game Studio."""

import streamlit as st

from game_studio.ui.settings_page import render_settings_page
from game_studio.ui.streamlit_app import main as render_home_page


def main() -> None:
    """Route between Streamlit pages."""
    st.set_page_config(page_title="Agent Game Studio")

    current_page = st.navigation(
        [
            st.Page(render_home_page, title="Home"),
            st.Page(render_settings_page, title="Settings"),
        ]
    )
    current_page.run()


main()
