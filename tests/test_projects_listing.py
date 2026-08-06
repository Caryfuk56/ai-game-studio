import json

from game_studio.config import project as project_config
from game_studio.domain.project import ProjectStatus, utc_now
from game_studio.services import project_storage
from game_studio.services.project_workflow import list_projects


def isolate_listing(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_config, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(
        project_config, "PROJECT_REGISTRY_PATH", tmp_path / "projects.json"
    )


def test_missing_registry_returns_empty_list(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)

    result = list_projects()

    assert result.entries == []
    assert result.issues == []


def test_valid_projects_are_listed(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    project_id, _ = project_storage.create_unique_project_workspace()
    now = utc_now()
    entry = project_storage.ProjectRegistryEntry(
        project_id=project_id,
        title="Moon Orchard",
        status=ProjectStatus.BRIEF_ACCEPTED,
        directory_name=project_id,
        created_at=now,
        updated_at=now,
    )
    project_storage.write_registry(project_storage.ProjectRegistry(projects=[entry]))

    result = list_projects()

    assert [item.project_id for item in result.entries] == [project_id]


def test_invalid_entry_does_not_hide_valid_entry(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    project_id, _ = project_storage.create_unique_project_workspace()
    now = utc_now()
    registry = {
        "projects": [
            {
                "project_id": project_id,
                "title": "Moon Orchard",
                "status": ProjectStatus.BRIEF_ACCEPTED.value,
                "directory_name": project_id,
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
            {"project_id": "bad"},
        ]
    }
    project_config.PROJECT_REGISTRY_PATH.write_text(
        json.dumps(registry),
        encoding="utf-8",
    )

    result = list_projects()

    assert len(result.entries) == 1
    assert result.issues


def test_missing_project_directory_is_reported(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    missing_id = "prj_" + "c" * 32
    now = utc_now()
    entry = project_storage.ProjectRegistryEntry(
        project_id=missing_id,
        title="Missing",
        status=ProjectStatus.NEEDS_CLARIFICATION,
        directory_name=missing_id,
        created_at=now,
        updated_at=now,
    )
    project_storage.write_registry(project_storage.ProjectRegistry(projects=[entry]))

    result = list_projects()

    assert len(result.entries) == 1
    assert result.issues[0].project_id == missing_id
