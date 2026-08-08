from game_studio.domain.project import ProjectStage, utc_now
from game_studio.services import project_navigation, project_storage
from game_studio.ui import session


def isolate_navigation(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)


def write_entry(project_id: str, title: str, tmp_path) -> None:  # noqa: ANN001
    directory_name = title.replace(" ", "_")
    project_storage.create_project_workspace(directory_name, title)
    now = utc_now()
    project_storage.write_registry(
        project_storage.ProjectRegistry(
            projects=[
                project_storage.ProjectRegistryEntry(
                    project_id=project_id,
                    title=title,
                    workspace=str(tmp_path / directory_name),
                    current_stage=ProjectStage.BRIEF_DRAFT,
                    created_at=now,
                    updated_at=now,
                )
            ]
        )
    )


def test_navigation_entries_are_built_from_registry(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_navigation(monkeypatch, tmp_path)
    project_id = "prj_" + "a" * 32
    write_entry(project_id, "Moon Orchard", tmp_path)

    entries = project_navigation.build_project_navigation_entries()

    assert [(entry.project_id, entry.label) for entry in entries] == [
        (project_id, "Moon Orchard")
    ]


def test_navigation_cache_is_reused_until_refresh(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_navigation(monkeypatch, tmp_path)
    state = {}
    first_id = "prj_" + "a" * 32
    second_id = "prj_" + "b" * 32
    write_entry(first_id, "First", tmp_path)

    first = session.get_project_navigation_cache(state)
    write_entry(second_id, "Second", tmp_path)
    cached = session.get_project_navigation_cache(state)
    refreshed = session.refresh_project_navigation_cache(state)

    assert [entry.project_id for entry in first] == [first_id]
    assert [entry.project_id for entry in cached] == [first_id]
    assert [entry.project_id for entry in refreshed] == [second_id]
