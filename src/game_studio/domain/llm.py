"""Domain contracts for LLM configuration and connection checks."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LlmProvider(StrEnum):
    """Supported LLM providers."""

    GEMINI = "gemini"


class ModelProfile(StrEnum):
    """Logical model profiles used by the studio."""

    REASONING = "reasoning"
    STANDARD = "standard"
    CHEAP = "cheap"


class ConnectionStatus(StrEnum):
    """Application-level result statuses for provider connectivity checks."""

    SUCCESS = "success"
    MISSING_API_KEY = "missing_api_key"
    AUTHENTICATION_ERROR = "authentication_error"
    MODEL_UNAVAILABLE = "model_unavailable"
    RATE_LIMITED = "rate_limited"
    TEMPORARY_ERROR = "temporary_error"
    UNKNOWN_ERROR = "unknown_error"


class LlmModelSelection(BaseModel):
    """Configured Gemini model ids for the studio's logical profiles."""

    model_config = ConfigDict(frozen=True)

    reasoning: str = Field(min_length=1)
    standard: str = Field(min_length=1)
    cheap: str = Field(min_length=1)

    @field_validator("reasoning", "standard", "cheap")
    @classmethod
    def validate_supported_model(cls, value: str) -> str:
        """Ensure selected models come from the central supported list."""
        from game_studio.config.gemini_models import get_supported_model_ids

        if value not in get_supported_model_ids():
            raise ValueError(f"Unsupported Gemini model '{value}'.")
        return value


class LlmConnectionResult(BaseModel):
    """Sanitized result of an LLM provider connectivity check."""

    model_config = ConfigDict(frozen=True)

    success: bool
    status: ConnectionStatus
    message: str = Field(min_length=1)
    provider: LlmProvider = LlmProvider.GEMINI
    profile: ModelProfile
    model: str = Field(min_length=1)
