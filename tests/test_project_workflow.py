from game_studio.config import project as project_config
from game_studio.domain.project import BriefStatus, ProjectStatus
from game_studio.services import project_workflow
from tests.project_fixtures import make_director_result


def isolate_workflow(monkeypatch, tmp_path):  # noqa: ANN001
    monkeypatch.setattr(project_config, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(
        project_config, "PROJECT_REGISTRY_PATH", tmp_path / "projects.json"
    )


def test_valid_initial_request_creates_project(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    result = project_workflow.start_project_brief(
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        director=lambda original, current, previous, feedback: make_director_result(),
    )

    assert result.success is True
    assert result.project is not None
    assert result.project.project_status is ProjectStatus.BRIEF_ACCEPTED
    assert result.brief_markdown is not None
    assert (tmp_path / "projects.json").exists()


def test_clarification_status_allows_feedback(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        director=lambda original, current, previous, feedback: make_director_result(
            BriefStatus.NEEDS_CLARIFICATION
        ),
    )

    second = project_workflow.revise_project_brief(
        first.project.project_id,  # type: ignore[union-attr]
        "No timer, please.",
        director=lambda original, current, previous, feedback: make_director_result(
            BriefStatus.ACCEPTED,
            title="Moon Orchard Accepted",
        ),
    )

    assert second.success is True
    assert second.project is not None
    assert second.project.project_status is ProjectStatus.BRIEF_ACCEPTED
    assert second.project.revision_attempts == 2
    assert second.project.user_feedback == ["No timer, please."]


def test_rejected_status_does_not_continue(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    result = project_workflow.start_project_brief(
        "A vague non-game request that should be rejected by the Director.",
        director=lambda original, current, previous, feedback: make_director_result(
            BriefStatus.REJECTED
        ),
    )

    assert result.success is True
    assert result.project is not None
    assert result.project.project_status is ProjectStatus.REJECTED


def test_max_revision_count_prevents_director_call(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)
    first = project_workflow.start_project_brief(
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        director=lambda original, current, previous, feedback: make_director_result(
            BriefStatus.NEEDS_CLARIFICATION
        ),
    )
    project = first.project.model_copy(update={"revision_attempts": 3})  # type: ignore[union-attr]
    project_workflow.write_project_state(project)
    called = False

    def director(original, current, previous, feedback):  # noqa: ANN001
        nonlocal called
        called = True
        return make_director_result()

    result = project_workflow.revise_project_brief(
        project.project_id,
        "More details.",
        director=director,
    )

    assert called is False
    assert result.success is False


def test_failed_write_does_not_return_approved(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    isolate_workflow(monkeypatch, tmp_path)

    def fail_write(project, markdown):  # noqa: ANN001
        raise project_workflow.ProjectStorageError("write failed")

    monkeypatch.setattr(project_workflow, "write_brief_markdown", fail_write)

    result = project_workflow.start_project_brief(
        "A cozy computer puzzle game about arranging gardens under moonlight.",
        director=lambda original, current, previous, feedback: make_director_result(),
    )

    assert result.success is False
    assert result.project is None
