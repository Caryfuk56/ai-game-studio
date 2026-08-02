"""Streamlit rendering for the Agent Game Studio home view."""

import streamlit as st

from game_studio.health import get_health_status


def main() -> None:
    """Render the Streamlit application."""
    status = get_health_status()

    st.set_page_config(page_title="Agent Game Studio")
    st.title("Agent Game Studio")

    if status.healthy:
        st.success(f"{status.label}: {status.message}")
    else:
        st.error(f"{status.label}: {status.message}")
