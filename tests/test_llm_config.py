import pytest
from pydantic import ValidationError

from game_studio.config import llm as llm_config
from game_studio.domain.llm import LlmModelSelection, ModelProfile


def test_model_profiles_are_stable() -> None:
    assert {profile.value for profile in ModelProfile} == {
        "reasoning",
        "standard",
        "cheap",
    }


def test_supported_models_are_centralized() -> None:
    assert llm_config.get_supported_model_ids() == (
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-pro-preview",
    )
    assert [option.model_id for option in llm_config.get_model_options()] == list(
        llm_config.get_supported_model_ids()
    )


def test_default_profile_resolution() -> None:
    assert llm_config.resolve_model_name(ModelProfile.REASONING) == "gemini-3.6-flash"
    assert llm_config.resolve_model_name(ModelProfile.STANDARD) == "gemini-3.6-flash"
    assert llm_config.resolve_model_name(ModelProfile.CHEAP) == "gemini-3.5-flash-lite"


def test_invalid_model_id_fails_validation() -> None:
    with pytest.raises(ValueError):
        llm_config.validate_model_id("gemini-latest")

    with pytest.raises(ValidationError):
        LlmModelSelection(
            reasoning="gemini-latest",
            standard="gemini-3.6-flash",
            cheap="gemini-3.5-flash-lite",
        )


def test_google_api_key_availability_uses_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.delenv(llm_config.GOOGLE_API_KEY_ENV_VAR, raising=False)
    assert llm_config.get_google_api_key() is None
    assert llm_config.has_google_api_key() is False

    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, "test-key")
    assert llm_config.get_google_api_key() == "test-key"
    assert llm_config.has_google_api_key() is True

    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, "   ")
    assert llm_config.get_google_api_key() is None


def test_load_environment_does_not_override_existing_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def fake_load_dotenv(dotenv_path, override: bool) -> None:  # noqa: ANN001
        calls.append((dotenv_path.name, override))

    monkeypatch.setattr(llm_config, "load_dotenv", fake_load_dotenv)

    llm_config.load_environment()

    assert calls == [(".env", False)]
