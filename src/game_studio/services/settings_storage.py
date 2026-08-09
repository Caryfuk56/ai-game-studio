"""Persistence for local application settings."""

import uuid
from pathlib import Path

from pydantic import ValidationError

from game_studio.config.image_models import validate_image_model_id
from game_studio.domain.settings import AppSettings

DEFAULT_WORKSPACE_ROOT = Path.cwd() / "workspaces"
SETTINGS_PATH = Path.cwd() / ".ai-game-studio" / "settings.json"


class SettingsStorageError(RuntimeError):
    """Raised when settings cannot be loaded or saved safely."""


def default_settings() -> AppSettings:
    """Return default settings for a local single-user installation."""
    return AppSettings(workspace_root=str(DEFAULT_WORKSPACE_ROOT.resolve()))


def load_settings() -> AppSettings:
    """Load persisted settings, returning defaults when none exist."""
    if not SETTINGS_PATH.exists():
        return default_settings()
    try:
        return AppSettings.model_validate_json(
            SETTINGS_PATH.read_text(encoding="utf-8")
        )
    except (OSError, ValidationError, ValueError) as error:
        raise SettingsStorageError("Could not load application settings.") from error


def save_settings(settings: AppSettings) -> AppSettings:
    """Persist application settings atomically."""
    workspace_root = Path(settings.workspace_root).expanduser()
    if workspace_root.exists() and not workspace_root.is_dir():
        raise SettingsStorageError("Workspace root must be a directory.")
    try:
        workspace_root.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SettingsStorageError("Workspace root is not accessible.") from error

    persisted = AppSettings(
        workspace_root=str(workspace_root.resolve()),
        image_model=settings.image_model,
    )
    _safe_write_text(SETTINGS_PATH, persisted.model_dump_json(indent=2))
    return persisted


def save_workspace_root(workspace_root: str) -> AppSettings:
    """Validate and persist the workspace root."""
    try:
        current = load_settings()
        settings = AppSettings(
            workspace_root=workspace_root,
            image_model=current.image_model,
        )
    except ValidationError as error:
        raise SettingsStorageError("Workspace root is invalid.") from error
    return save_settings(settings)


def save_image_model(image_model: str) -> AppSettings:
    """Validate and persist the selected image model."""
    try:
        validated = validate_image_model_id(image_model.strip())
        settings = load_settings().model_copy(update={"image_model": validated})
    except (ValidationError, ValueError) as error:
        raise SettingsStorageError("Image model is invalid.") from error
    return save_settings(settings)


def get_workspace_root() -> Path:
    """Return the configured workspace root."""
    return Path(load_settings().workspace_root).resolve()


def get_image_model() -> str:
    """Return the configured Gemini image model."""
    return load_settings().image_model


def _safe_write_text(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        temp_path.write_text(content, encoding="utf-8")
        temp_path.replace(path)
    except OSError as error:
        raise SettingsStorageError(f"Could not write {path.name}.") from error
