"""LLM configuration, model selection, and secret loading."""

import os
from pathlib import Path

from dotenv import load_dotenv

from game_studio.config.gemini_models import (
    GEMINI_3_1_PRO_MODEL_ID,
    GEMINI_3_5_FLASH_LITE_MODEL_ID,
    GEMINI_3_6_FLASH_MODEL_ID,
    SUPPORTED_GEMINI_MODELS,
    GeminiModelOption,
    get_supported_model_ids,
)
from game_studio.domain.llm import LlmModelSelection, ModelProfile

GOOGLE_API_KEY_ENV_VAR = "GOOGLE_API_KEY"

DEFAULT_MODEL_SELECTION = LlmModelSelection(
    reasoning=GEMINI_3_1_PRO_MODEL_ID,
    standard=GEMINI_3_6_FLASH_MODEL_ID,
    cheap=GEMINI_3_5_FLASH_LITE_MODEL_ID,
)


def get_model_options() -> tuple[GeminiModelOption, ...]:
    """Return supported Gemini model options."""
    return SUPPORTED_GEMINI_MODELS


def validate_model_id(model_id: str) -> str:
    """Return a supported model id or raise ValueError."""
    if model_id not in get_supported_model_ids():
        supported = ", ".join(get_supported_model_ids())
        raise ValueError(
            f"Unsupported Gemini model '{model_id}'. Supported: {supported}."
        )
    return model_id


def resolve_model_name(
    profile: ModelProfile,
    selection: LlmModelSelection | None = None,
) -> str:
    """Resolve the configured model name for a profile."""
    active_selection = selection or DEFAULT_MODEL_SELECTION
    model_by_profile = {
        ModelProfile.REASONING: active_selection.reasoning,
        ModelProfile.STANDARD: active_selection.standard,
        ModelProfile.CHEAP: active_selection.cheap,
    }
    return validate_model_id(model_by_profile[profile])


def load_environment() -> None:
    """Load local environment variables without overriding real environment values."""
    project_root = Path(__file__).resolve().parents[3]
    load_dotenv(project_root / ".env", override=False)


def get_google_api_key() -> str | None:
    """Return the configured Google API key, if present."""
    load_environment()
    value = os.getenv(GOOGLE_API_KEY_ENV_VAR)
    if value is None or not value.strip():
        return None
    return value


def has_google_api_key() -> bool:
    """Return whether a Google API key is configured."""
    return get_google_api_key() is not None
