"""Trusted Git operations for project repositories."""

import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

GIT_TIMEOUT_SECONDS = 30


class GitCommandResult(BaseModel):
    """Captured result from a trusted Git command."""

    success: bool
    command: tuple[str, ...]
    return_code: int | None
    stdout: str = Field(default="")
    stderr: str = Field(default="")


def initialize_repository(project_path: Path) -> GitCommandResult:
    """Initialize and commit a new project repository."""
    init_result = _run_git(("git", "init"), project_path)
    if not init_result.success:
        return init_result
    return commit_all(project_path, "Initialize project")


def commit_all(project_path: Path, message: str) -> GitCommandResult:
    """Commit all project changes using a trusted commit message."""
    add_result = _run_git(("git", "add", "."), project_path)
    if not add_result.success:
        return add_result
    return _run_git(("git", "commit", "-m", message), project_path)


def get_current_branch(project_path: Path) -> GitCommandResult:
    """Return the current Git branch using a trusted command."""
    return _run_git(("git", "branch", "--show-current"), project_path)


def get_status(project_path: Path) -> GitCommandResult:
    """Return porcelain Git status using a trusted command."""
    return _run_git(("git", "status", "--porcelain"), project_path)


def repository_exists(project_path: Path) -> GitCommandResult:
    """Return whether the path is inside a Git work tree."""
    return _run_git(("git", "rev-parse", "--is-inside-work-tree"), project_path)


def is_clean(project_path: Path) -> GitCommandResult:
    """Return success only when the Git work tree is clean."""
    status_result = get_status(project_path)
    if not status_result.success:
        return status_result
    if status_result.stdout.strip():
        return GitCommandResult(
            success=False,
            command=status_result.command,
            return_code=status_result.return_code,
            stdout=status_result.stdout,
            stderr="Git working tree has uncommitted changes.",
        )
    return status_result


def _run_git(command: tuple[str, ...], cwd: Path) -> GitCommandResult:
    try:
        completed = subprocess.run(
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
    except FileNotFoundError as error:
        return GitCommandResult(
            success=False,
            command=command,
            return_code=None,
            stderr=str(error),
        )
    except subprocess.TimeoutExpired as error:
        return GitCommandResult(
            success=False,
            command=command,
            return_code=None,
            stdout=error.stdout or "",
            stderr="Git command timed out.",
        )
    return GitCommandResult(
        success=completed.returncode == 0,
        command=command,
        return_code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )
