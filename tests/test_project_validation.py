from game_studio.domain.project import BriefAnalysisStatus
from game_studio.services import project_storage, project_workflow
from game_studio.validation.project import (
    normalize_project_directory_name,
    validate_initial_request,
    validate_project_name,
)
from tests.project_fixtures import make_project_brief_creator_result


def test_empty_request_is_rejected_before_creator_call() -> None:
    called = False

    def creator(*args):  # noqa: ANN002, ANN003
        nonlocal called
        called = True
        return make_project_brief_creator_result()

    result = project_workflow.start_project_brief("Test Project", "", creator=creator)

    assert called is False
    assert result.success is False


def test_too_short_request_is_rejected() -> None:
    result = validate_initial_request("game")

    assert result.valid is False


def test_overlong_request_is_rejected() -> None:
    result = validate_initial_request("x" * 5000)

    assert result.valid is False


def test_valid_request_reaches_creator(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.setattr(project_storage, "get_workspace_root", lambda: tmp_path)
    called = False

    def creator(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        assert current is None
        assert previous == []
        assert feedback is None
        return make_project_brief_creator_result(
            BriefAnalysisStatus.ACCEPTED,
            title="Valid Project",
        )

    result = project_workflow.start_project_brief(
        "Valid Project",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=creator,
        git_init=lambda path: project_workflow.GitCommandResult(
            success=True,
            command=("git", "commit"),
            return_code=0,
        ),
    )

    assert called is True
    assert result.success is True


def test_project_name_is_required_before_creator_call() -> None:
    called = False

    def creator(*args):  # noqa: ANN002, ANN003
        nonlocal called
        called = True
        return make_project_brief_creator_result()

    result = project_workflow.start_project_brief(
        "",
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        creator=creator,
    )

    assert called is False
    assert result.success is False


def test_project_directory_name_normalizes_spaces_and_special_characters() -> None:
    assert (
        normalize_project_directory_name(" Classic Two-Player Pong! ")
        == "Classic_Two-Player_Pong"
    )


def test_project_directory_name_prevents_path_traversal() -> None:
    assert normalize_project_directory_name("../Dungeon Escape") == "Dungeon_Escape"


def test_project_name_with_empty_normalized_name_is_rejected() -> None:
    assert validate_project_name("///...").valid is False
