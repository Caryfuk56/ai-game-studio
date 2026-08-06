"""Streamlit session helpers for UI-only settings state."""

from collections.abc import MutableMapping
from typing import Any

import streamlit as st
from pydantic import ValidationError

from game_studio.config.llm import DEFAULT_MODEL_SELECTION
from game_studio.domain.llm import LlmModelSelection, ModelProfile

LLM_MODEL_SELECTION_KEY = "llm_model_selection"
OPEN_PROJECT_ID_KEY = "open_project_id"
LAST_PROJECT_RESULT_KEY = "last_project_result"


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


def set_open_project_id(
    project_id: str,
    session_state: MutableMapping[str, Any] | None = None,
) -> None:
    """Store the project ID selected in the UI."""
    state = session_state if session_state is not None else st.session_state
    state[OPEN_PROJECT_ID_KEY] = project_id


def get_open_project_id(
    session_state: MutableMapping[str, Any] | None = None,
) -> str | None:
    """Return the UI-selected project ID, if any."""
    state = session_state if session_state is not None else st.session_state
    value = state.get(OPEN_PROJECT_ID_KEY)
    return value if isinstance(value, str) else None


def set_last_project_result(
    result: Any,
    session_state: MutableMapping[str, Any] | None = None,
) -> None:
    """Store the last transient project workflow result for UI rerenders."""
    state = session_state if session_state is not None else st.session_state
    state[LAST_PROJECT_RESULT_KEY] = result


def get_last_project_result(
    session_state: MutableMapping[str, Any] | None = None,
) -> Any | None:
    """Return the last transient project workflow result."""
    state = session_state if session_state is not None else st.session_state
    return state.get(LAST_PROJECT_RESULT_KEY)
