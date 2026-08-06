import pytest

from game_studio.domain.project import (
    BriefStatus,
    ProjectRegistryEntry,
    ProjectState,
    ProjectStatus,
    utc_now,
)
from game_studio.services import project_storage
from tests.project_fixtures import make_director_result


@pytest.fixture
def isolated_storage(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(
        project_storage.project_config, "PROJECTS_ROOT", tmp_path / "projects"
    )
    monkeypatch.setattr(
        project_storage.project_config,
        "PROJECT_REGISTRY_PATH",
        tmp_path / "projects.json",
    )
    return tmp_path


def make_project(project_id: str) -> ProjectState:
    now = utc_now()
    result = make_director_result(BriefStatus.ACCEPTED)
    return ProjectState(
        project_id=project_id,
        title=result.title,
        original_user_request="A computer game about moon farming.",
        brief_status=result.status,
        project_status=ProjectStatus.BRIEF_ACCEPTED,
        current_director_result=result,
        revision_attempts=1,
        created_at=now,
        updated_at=now,
    )


def test_workspace_created_inside_configured_root(isolated_storage) -> None:  # noqa: ANN001
    project_id, path = project_storage.create_unique_project_workspace()

    assert project_id.startswith("prj_")
    assert path.parent == project_storage.get_projects_root().resolve()
    assert (path / "studio").is_dir()
    assert (path / "repository").is_dir()
    assert (path / "logs").is_dir()


def test_project_ids_are_safe_and_unique() -> None:
    first = project_storage.generate_project_id()
    second = project_storage.generate_project_id()

    assert first != second
    assert project_storage.validate_project_id(first) == first
    with pytest.raises(ValueError):
        project_storage.validate_project_id("../bad")


def test_project_metadata_and_brief_persist(isolated_storage) -> None:  # noqa: ANN001
    project_id, _ = project_storage.create_unique_project_workspace()
    project = make_project(project_id)

    project_storage.write_project_state(project)
    project_storage.write_brief_markdown(project, "# Brief\n")

    assert project_storage.read_project_state(project_id).project_id == project_id
    assert project_storage.read_brief_markdown(project) == "# Brief\n"


def test_registry_update_preserves_unrelated_entries(isolated_storage) -> None:  # noqa: ANN001
    now = utc_now()
    first = ProjectRegistryEntry(
        project_id="prj_" + "a" * 32,
        title="First",
        status=ProjectStatus.NEEDS_CLARIFICATION,
        directory_name="prj_" + "a" * 32,
        created_at=now,
        updated_at=now,
    )
    second = ProjectRegistryEntry(
        project_id="prj_" + "b" * 32,
        title="Second",
        status=ProjectStatus.BRIEF_ACCEPTED,
        directory_name="prj_" + "b" * 32,
        created_at=now,
        updated_at=now,
    )

    project_storage.write_registry(project_storage.ProjectRegistry(projects=[first]))
    project_storage.upsert_registry_entry(second)

    registry = project_storage.read_registry()
    assert {entry.project_id for entry in registry.projects} == {
        first.project_id,
        second.project_id,
    }
