"""Domain contracts for persisted application settings."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from game_studio.config.image_models import (
    DEFAULT_IMAGE_MODEL_ID,
    validate_image_model_id,
)


class AppSettings(BaseModel):
    """Persisted local application settings."""

    model_config = ConfigDict(frozen=True)

    workspace_root: str = Field(min_length=1, max_length=1000)
    image_model: str = Field(
        default=DEFAULT_IMAGE_MODEL_ID,
        min_length=1,
        max_length=120,
    )

    @field_validator("workspace_root")
    @classmethod
    def validate_workspace_root(cls, value: str) -> str:
        """Validate a workspace root string without touching the filesystem."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("Workspace root is required.")
        path = Path(normalized).expanduser()
        if not path.is_absolute():
            raise ValueError("Workspace root must be an absolute path.")
        return str(path)

    @field_validator("image_model")
    @classmethod
    def validate_image_model(cls, value: str) -> str:
        """Validate the configured image model identifier."""
        return validate_image_model_id(value.strip())


class SettingsResult(BaseModel):
    """Result for settings operations exposed to the UI."""

    success: bool
    settings: AppSettings | None = None
    message: str
