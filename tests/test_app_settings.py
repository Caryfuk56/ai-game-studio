from pathlib import Path

import pytest

from game_studio.config.image_models import (
    DEFAULT_IMAGE_MODEL_ID,
    GEMINI_3_1_FLASH_IMAGE_MODEL_ID,
)
from game_studio.services import settings_storage


def isolate_settings(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(settings_storage, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(
        settings_storage,
        "DEFAULT_WORKSPACE_ROOT",
        tmp_path / "default-workspace",
    )


def test_missing_settings_file_returns_default(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)

    settings = settings_storage.load_settings()

    assert settings.workspace_root == str((tmp_path / "default-workspace").resolve())
    assert settings.image_model == DEFAULT_IMAGE_MODEL_ID


def test_saved_workspace_root_survives_reload(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)
    workspace = tmp_path / "configured-workspace"

    saved = settings_storage.save_workspace_root(str(workspace))
    reloaded = settings_storage.load_settings()

    assert saved.workspace_root == str(workspace.resolve())
    assert reloaded == saved
    assert workspace.is_dir()
    assert reloaded.image_model == DEFAULT_IMAGE_MODEL_ID


def test_saved_image_model_survives_reload(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)

    saved = settings_storage.save_image_model(GEMINI_3_1_FLASH_IMAGE_MODEL_ID)
    reloaded = settings_storage.load_settings()

    assert saved.image_model == GEMINI_3_1_FLASH_IMAGE_MODEL_ID
    assert reloaded.image_model == GEMINI_3_1_FLASH_IMAGE_MODEL_ID


def test_invalid_image_model_is_rejected(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)

    with pytest.raises(settings_storage.SettingsStorageError):
        settings_storage.save_image_model("imagen-old-preview")


def test_invalid_workspace_root_is_rejected(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)

    with pytest.raises(settings_storage.SettingsStorageError):
        settings_storage.save_workspace_root("relative-workspace")


def test_existing_file_workspace_root_is_rejected(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)
    file_path = tmp_path / "not-a-directory"
    file_path.write_text("x", encoding="utf-8")

    with pytest.raises(settings_storage.SettingsStorageError):
        settings_storage.save_workspace_root(str(file_path))


def test_settings_write_does_not_leave_temp_file(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_settings(monkeypatch, tmp_path)

    settings_storage.save_workspace_root(str(tmp_path / "workspace"))

    leftovers = list(Path(tmp_path).glob("*.tmp"))
    assert leftovers == []
