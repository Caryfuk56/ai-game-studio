import subprocess

from game_studio.services import git as git_service


class Completed:
    def __init__(self, returncode: int = 0) -> None:
        self.returncode = returncode
        self.stdout = "out"
        self.stderr = "err"


def test_commit_all_uses_fixed_git_commands(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    calls = []

    def fake_run(command, **kwargs):  # noqa: ANN001
        calls.append((tuple(command), kwargs["cwd"], kwargs["shell"]))
        return Completed()

    monkeypatch.setattr(git_service.subprocess, "run", fake_run)

    result = git_service.commit_all(tmp_path, "Approve Project Brief")

    assert result.success is True
    assert calls == [
        (("git", "add", "."), tmp_path, False),
        (("git", "commit", "-m", "Approve Project Brief"), tmp_path, False),
    ]


def test_initialize_repository_runs_init_before_commit(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    calls = []

    def fake_run(command, **kwargs):  # noqa: ANN001
        calls.append(tuple(command))
        return Completed()

    monkeypatch.setattr(git_service.subprocess, "run", fake_run)

    result = git_service.initialize_repository(tmp_path)

    assert result.success is True
    assert calls == [
        ("git", "init"),
        ("git", "add", "."),
        ("git", "commit", "-m", "Initialize project"),
    ]


def test_nonzero_exit_returns_failure(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    def fake_run(command, **kwargs):  # noqa: ANN001
        return Completed(returncode=1)

    monkeypatch.setattr(git_service.subprocess, "run", fake_run)

    result = git_service.commit_all(tmp_path, "Approve Project Brief")

    assert result.success is False
    assert result.return_code == 1


def test_timeout_returns_failure(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    def fake_run(command, **kwargs):  # noqa: ANN001
        raise subprocess.TimeoutExpired(command, timeout=1)

    monkeypatch.setattr(git_service.subprocess, "run", fake_run)

    result = git_service.commit_all(tmp_path, "Approve Project Brief")

    assert result.success is False
    assert result.stderr == "Git command timed out."
