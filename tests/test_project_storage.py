import pytest

from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    ProjectBriefDocumentState,
    ProjectRegistryEntry,
    ProjectStage,
    ProjectState,
    utc_now,
)
from game_studio.services import project_storage
from tests.project_fixtures import make_project_brief_creator_result


@pytest.fixture
def isolated_storage(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)
    return tmp_path


def make_project(project_id: str) -> ProjectState:
    now = utc_now()
    result = make_project_brief_creator_result(BriefAnalysisStatus.ACCEPTED)
    return ProjectState(
        project_id=project_id,
        title=result.title,
        directory_name="Moon_Orchard",
        original_user_request="A computer game about moon farming.",
        current_stage=ProjectStage.BRIEF_DRAFT,
        project_brief=ProjectBriefDocumentState(
            analysis_status=result.status,
            approval_status=BriefApprovalStatus.DRAFT,
            created_at=now,
            updated_at=now,
        ),
        current_project_brief_result=result,
        revision_attempts=1,
        created_at=now,
        updated_at=now,
    )


def test_workspace_created_inside_configured_root(isolated_storage) -> None:  # noqa: ANN001
    project_id, path = project_storage.create_named_project_workspace(
        "Classic_Two-Player_Pong",
        "Classic Two-Player Pong",
    )

    assert project_id.startswith("prj_")
    assert path == isolated_storage / "Classic_Two-Player_Pong"
    assert "projects" not in path.relative_to(isolated_storage).parts
    assert (path / "studio").is_dir()
    assert (path / "repository").is_dir()
    assert (path / "logs").is_dir()
    assert (path / ".gitignore").is_file()
    assert (path / "README.md").is_file()


def test_project_ids_are_safe_and_unique() -> None:
    first = project_storage.generate_project_id()
    second = project_storage.generate_project_id()

    assert first != second
    assert project_storage.validate_project_id(first) == first
    with pytest.raises(ValueError):
        project_storage.validate_project_id("../bad")


def test_project_metadata_and_brief_persist(isolated_storage) -> None:  # noqa: ANN001
    project_id, _ = project_storage.create_named_project_workspace(
        "Moon_Orchard",
        "Moon Orchard",
    )
    project = make_project(project_id)

    project_storage.write_project_state(project)
    project_storage.write_brief_markdown(project, "# Brief\n")

    assert project_storage.read_project_state(project_id).project_id == project_id
    assert project_storage.project_document_exists(project, "studio/project-brief.md")
    assert not project_storage.project_document_exists(project, "studio/missing.md")
    assert project_storage.read_project_state(project_id).title == "Moon Orchard"
    assert (
        project_storage.read_project_state(project_id).directory_name == "Moon_Orchard"
    )
    assert project_storage.read_brief_markdown(project) == "# Brief\n"


def test_binary_project_artifact_persists(isolated_storage) -> None:  # noqa: ANN001
    project_id, _ = project_storage.create_named_project_workspace(
        "Moon_Orchard",
        "Moon Orchard",
    )
    project = make_project(project_id)
    project_storage.write_project_state(project)

    project_storage.write_project_binary(
        project,
        "studio/visual-reference.png",
        b"\x89PNG\r\n",
    )

    assert project_storage.project_binary_exists(project, "studio/visual-reference.png")
    assert (
        project_storage.read_project_binary(project, "studio/visual-reference.png")
        == b"\x89PNG\r\n"
    )


def test_binary_project_artifact_rejects_traversal(isolated_storage) -> None:  # noqa: ANN001
    project_id, _ = project_storage.create_named_project_workspace(
        "Moon_Orchard",
        "Moon Orchard",
    )
    project = make_project(project_id)
    project_storage.write_project_state(project)

    with pytest.raises(project_storage.ProjectStorageError):
        project_storage.write_project_binary(project, "../escape.png", b"bad")


def test_registry_update_preserves_unrelated_entries(isolated_storage) -> None:  # noqa: ANN001
    now = utc_now()
    first = ProjectRegistryEntry(
        project_id="prj_" + "a" * 32,
        title="First",
        workspace=str(isolated_storage / "First"),
        current_stage=ProjectStage.BRIEF_DRAFT,
        created_at=now,
        updated_at=now,
    )
    second = ProjectRegistryEntry(
        project_id="prj_" + "b" * 32,
        title="Second",
        workspace=str(isolated_storage / "Second"),
        current_stage=ProjectStage.BRIEF_APPROVED,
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
    assert "concept_summary" not in project_storage.get_registry_path().read_text(
        encoding="utf-8"
    )


def test_duplicate_project_directory_is_rejected(isolated_storage) -> None:  # noqa: ANN001
    project_storage.create_named_project_workspace("Duplicate", "Duplicate")

    with pytest.raises(project_storage.ProjectStorageError):
        project_storage.create_named_project_workspace("Duplicate", "Duplicate")
