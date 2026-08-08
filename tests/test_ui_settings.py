from game_studio.config.llm import DEFAULT_MODEL_SELECTION, get_model_options
from game_studio.domain.llm import ModelProfile
from game_studio.services import settings_storage
from game_studio.ui import settings_page
from game_studio.ui.session import (
    LLM_MODEL_SELECTION_KEY,
    get_model_selection_state,
    set_model_for_profile,
)


def test_model_selection_state_initializes_defaults() -> None:
    session_state = {}

    selection = get_model_selection_state(session_state)

    assert selection == DEFAULT_MODEL_SELECTION
    assert session_state[LLM_MODEL_SELECTION_KEY] == DEFAULT_MODEL_SELECTION


def test_invalid_model_selection_state_falls_back_to_defaults() -> None:
    session_state = {
        LLM_MODEL_SELECTION_KEY: {
            "reasoning": "gemini-latest",
            "standard": "gemini-3.6-flash",
            "cheap": "gemini-3.5-flash-lite",
        }
    }

    selection = get_model_selection_state(session_state)

    assert selection == DEFAULT_MODEL_SELECTION


def test_set_model_for_profile_updates_only_one_profile() -> None:
    session_state = {}

    selection = set_model_for_profile(
        ModelProfile.REASONING,
        "gemini-3.5-flash",
        session_state,
    )

    assert selection.reasoning == "gemini-3.5-flash"
    assert selection.standard == DEFAULT_MODEL_SELECTION.standard
    assert selection.cheap == DEFAULT_MODEL_SELECTION.cheap


def test_settings_page_labels_use_central_model_options() -> None:
    option = get_model_options()[0]

    label = settings_page._format_model_label(option.model_id)

    assert option.label in label
    assert option.model_id in label


def test_workspace_root_settings_helper_round_trips(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings_storage, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(
        settings_storage,
        "DEFAULT_WORKSPACE_ROOT",
        tmp_path / "default-workspace",
    )

    saved = settings_storage.save_workspace_root(str(tmp_path / "workspace"))

    assert settings_storage.load_settings() == saved
