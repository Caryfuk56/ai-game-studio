"""Streamlit Settings page for Gemini model configuration."""

import streamlit as st

from game_studio.config.llm import get_model_options, has_google_api_key
from game_studio.domain.llm import ModelProfile
from game_studio.services.llm import test_connection
from game_studio.ui.session import get_model_selection_state, set_model_for_profile


def render_settings_page() -> None:
    """Render the Settings page."""
    st.title("Settings")
    st.subheader("Google Gemini")

    if has_google_api_key():
        st.success("API key configured")
    else:
        st.warning("API key not configured")

    selection = get_model_selection_state()
    options = get_model_options()
    option_ids = [option.model_id for option in options]

    for profile, label in (
        (ModelProfile.REASONING, "Reasoning model"),
        (ModelProfile.STANDARD, "Standard model"),
        (ModelProfile.CHEAP, "Cheap model"),
    ):
        current_model = getattr(selection, profile.value)
        selected_model = st.selectbox(
            label,
            options=option_ids,
            index=option_ids.index(current_model),
            format_func=_format_model_label,
            key=f"llm_model_{profile.value}",
        )
        selection = set_model_for_profile(profile, selected_model)

    if st.button("Test Gemini connection"):
        result = test_connection(selection=selection)
        if result.success:
            st.success(result.message)
        else:
            st.error(result.message)


def _format_model_label(model_id: str) -> str:
    options_by_id = {option.model_id: option for option in get_model_options()}
    option = options_by_id[model_id]
    return f"{option.label} ({option.model_id})"
