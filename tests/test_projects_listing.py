import json

from game_studio.domain.project import ProjectStage, utc_now
from game_studio.services import project_storage
from game_studio.services.project_workflow import list_projects


def isolate_listing(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)


def test_missing_registry_returns_empty_list(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)

    result = list_projects()

    assert result.entries == []
    assert result.issues == []


def test_valid_projects_are_listed(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    project_id, _ = project_storage.create_named_project_workspace(
        "Moon_Orchard",
        "Moon Orchard",
    )
    now = utc_now()
    entry = project_storage.ProjectRegistryEntry(
        project_id=project_id,
        title="Moon Orchard",
        workspace=str(tmp_path / "Moon_Orchard"),
        current_stage=ProjectStage.BRIEF_APPROVED,
        created_at=now,
        updated_at=now,
    )
    project_storage.write_registry(project_storage.ProjectRegistry(projects=[entry]))

    result = list_projects()

    assert [item.project_id for item in result.entries] == [project_id]


def test_invalid_entry_does_not_hide_valid_entry(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    project_id, _ = project_storage.create_named_project_workspace(
        "Moon_Orchard",
        "Moon Orchard",
    )
    now = utc_now()
    registry = {
        "projects": [
            {
                "project_id": project_id,
                "title": "Moon Orchard",
                "workspace": str(tmp_path / "Moon_Orchard"),
                "current_stage": ProjectStage.BRIEF_APPROVED.value,
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            },
            {"project_id": "bad"},
        ]
    }
    project_storage.get_registry_path().write_text(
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
        workspace=str(tmp_path / "Missing"),
        current_stage=ProjectStage.BRIEF_DRAFT,
        created_at=now,
        updated_at=now,
    )
    project_storage.write_registry(project_storage.ProjectRegistry(projects=[entry]))

    result = list_projects()

    assert len(result.entries) == 1
    assert result.issues[0].project_id == missing_id


def test_listing_survives_restart_like_reload(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_listing(monkeypatch, tmp_path)
    project_id, _ = project_storage.create_named_project_workspace(
        "Persisted",
        "Persisted",
    )
    now = utc_now()
    entry = project_storage.ProjectRegistryEntry(
        project_id=project_id,
        title="Persisted",
        workspace=str(tmp_path / "Persisted"),
        current_stage=ProjectStage.BRIEF_DRAFT,
        created_at=now,
        updated_at=now,
    )
    project_storage.write_registry(project_storage.ProjectRegistry(projects=[entry]))

    first = list_projects()
    second = list_projects()

    assert first.entries == second.entries
