"""Streamlit session helpers for UI-only settings state."""

from collections.abc import MutableMapping
from typing import Any

import streamlit as st
from pydantic import ValidationError

from game_studio.config.llm import DEFAULT_MODEL_SELECTION
from game_studio.domain.llm import LlmModelSelection, ModelProfile

LLM_MODEL_SELECTION_KEY = "llm_model_selection"


def get_model_selection_state(
    session_state: MutableMapping[str, Any] | None = None,
) -> LlmModelSelection:
    """Return the current UI model selection, repairing invalid state."""
    state = session_state if session_state is not None else st.session_state
    raw_selection = state.get(LLM_MODEL_SELECTION_KEY)

    if isinstance(raw_selection, LlmModelSelection):
        return raw_selection

    try:
        selection = LlmModelSelection.model_validate(raw_selection)
    except ValidationError:
        selection = DEFAULT_MODEL_SELECTION
    except TypeError:
        selection = DEFAULT_MODEL_SELECTION

    state[LLM_MODEL_SELECTION_KEY] = selection
    return selection


def set_model_for_profile(
    profile: ModelProfile,
    model_id: str,
    session_state: MutableMapping[str, Any] | None = None,
) -> LlmModelSelection:
    """Update one selected model in UI session state."""
    state = session_state if session_state is not None else st.session_state
    current = get_model_selection_state(state)
    values = current.model_dump()
    values[profile.value] = model_id
    selection = LlmModelSelection.model_validate(values)
    state[LLM_MODEL_SELECTION_KEY] = selection
    return selection
