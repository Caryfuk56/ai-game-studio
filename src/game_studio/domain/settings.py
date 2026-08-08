"""Domain contracts for persisted application settings."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AppSettings(BaseModel):
    """Persisted local application settings."""

    model_config = ConfigDict(frozen=True)

    workspace_root: str = Field(min_length=1, max_length=1000)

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


class SettingsResult(BaseModel):
    """Result for settings operations exposed to the UI."""

    success: bool
    settings: AppSettings | None = None
    message: str
