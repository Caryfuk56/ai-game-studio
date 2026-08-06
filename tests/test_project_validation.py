from game_studio.config import project as project_config
from game_studio.domain.project import BriefStatus
from game_studio.services import project_workflow
from game_studio.validation.project import validate_initial_request
from tests.project_fixtures import make_director_result


def test_empty_request_is_rejected_before_director_call() -> None:
    called = False

    def director(*args):  # noqa: ANN002, ANN003
        nonlocal called
        called = True
        return make_director_result()

    result = project_workflow.start_project_brief("", director=director)

    assert called is False
    assert result.success is False


def test_too_short_request_is_rejected() -> None:
    result = validate_initial_request("game")

    assert result.valid is False


def test_overlong_request_is_rejected() -> None:
    result = validate_initial_request("x" * 5000)

    assert result.valid is False


def test_valid_request_reaches_director(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.setattr(project_config, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(
        project_config,
        "PROJECT_REGISTRY_PATH",
        tmp_path / "projects.json",
    )
    called = False

    def director(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        assert current is None
        assert previous == []
        assert feedback is None
        return make_director_result(BriefStatus.ACCEPTED, title="Valid Project")

    result = project_workflow.start_project_brief(
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        director=director,
    )

    assert called is True
    assert result.success is True
