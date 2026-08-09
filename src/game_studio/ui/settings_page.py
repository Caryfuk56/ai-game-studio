"""Streamlit Settings page for Gemini model configuration."""

import streamlit as st

from game_studio.config.image_models import SUPPORTED_IMAGE_MODELS
from game_studio.config.llm import get_model_options, has_google_api_key
from game_studio.domain.llm import ModelProfile
from game_studio.services.llm import test_connection
from game_studio.services.settings_storage import (
    SettingsStorageError,
    load_settings,
    save_image_model,
    save_workspace_root,
)
from game_studio.ui.session import get_model_selection_state, set_model_for_profile


def render_settings_page() -> None:
    """Render the Settings page."""
    st.title("Settings")
    _render_workspace_settings()
    st.divider()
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

    st.divider()
    st.subheader("Gemini Image Generation")
    _render_image_model_settings()


def _render_workspace_settings() -> None:
    st.subheader("Workspace")
    try:
        settings = load_settings()
        workspace_root = settings.workspace_root
    except SettingsStorageError as error:
        st.error(str(error))
        workspace_root = ""

    selected_root = st.text_input(
        "Workspace root",
        value=workspace_root,
        help="Projects are stored under this directory, outside the studio repo.",
    )
    if st.button("Save workspace root"):
        try:
            saved = save_workspace_root(selected_root)
        except SettingsStorageError as error:
            st.error(str(error))
        else:
            st.success(f"Workspace root saved: {saved.workspace_root}")


def _format_model_label(model_id: str) -> str:
    options_by_id = {option.model_id: option for option in get_model_options()}
    option = options_by_id[model_id]
    return f"{option.label} ({option.model_id})"


def _render_image_model_settings() -> None:
    try:
        settings = load_settings()
        current_model = settings.image_model
    except SettingsStorageError as error:
        st.error(str(error))
        current_model = SUPPORTED_IMAGE_MODELS[0].model_id

    option_ids = [option.model_id for option in SUPPORTED_IMAGE_MODELS]
    selected_model = st.selectbox(
        "Image model",
        options=option_ids,
        index=option_ids.index(current_model) if current_model in option_ids else 0,
        format_func=_format_image_model_label,
        key="image_model",
    )
    if st.button("Save image model"):
        try:
            saved = save_image_model(selected_model)
        except SettingsStorageError as error:
            st.error(str(error))
        else:
            st.success(f"Image model saved: {saved.image_model}")


def _format_image_model_label(model_id: str) -> str:
    options_by_id = {option.model_id: option for option in SUPPORTED_IMAGE_MODELS}
    option = options_by_id[model_id]
    return f"{option.label} ({option.model_id})"
