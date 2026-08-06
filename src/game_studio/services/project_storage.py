"""Filesystem storage for project workspaces and registry."""

import json
import re
import uuid
from pathlib import Path

from pydantic import ValidationError

from game_studio.config import project as project_config
from game_studio.domain.project import (
    ProjectIssue,
    ProjectRegistry,
    ProjectRegistryEntry,
    ProjectState,
)


class ProjectStorageError(RuntimeError):
    """Raised when project storage cannot complete safely."""


def generate_project_id() -> str:
    """Generate a trusted project ID."""
    return f"{project_config.PROJECT_ID_PREFIX}{uuid.uuid4().hex}"


def validate_project_id(project_id: str) -> str:
    """Validate a trusted project ID."""
    if not re.fullmatch(project_config.PROJECT_ID_PATTERN, project_id):
        raise ValueError(f"Invalid project ID '{project_id}'.")
    return project_id


def get_projects_root() -> Path:
    """Return the configured projects root."""
    return project_config.PROJECTS_ROOT


def get_registry_path() -> Path:
    """Return the configured registry path."""
    return project_config.PROJECT_REGISTRY_PATH


def resolve_project_path(project_id: str) -> Path:
    """Resolve a project path and ensure it stays under the projects root."""
    validate_project_id(project_id)
    root = get_projects_root().resolve()
    path = (root / project_id).resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"Project path escaped projects root: {project_id}.")
    return path


def create_project_workspace(project_id: str) -> Path:
    """Create a project workspace directory structure."""
    path = resolve_project_path(project_id)
    if path.exists():
        raise ProjectStorageError(f"Project workspace already exists: {project_id}.")
    (path / "studio").mkdir(parents=True, exist_ok=False)
    (path / "repository").mkdir(parents=True, exist_ok=False)
    (path / "logs").mkdir(parents=True, exist_ok=False)
    return path


def create_unique_project_workspace() -> tuple[str, Path]:
    """Create a unique project workspace."""
    for _ in range(10):
        project_id = generate_project_id()
        path = resolve_project_path(project_id)
        if not path.exists():
            return project_id, create_project_workspace(project_id)
    raise ProjectStorageError("Could not allocate a unique project workspace.")


def project_exists(project_id: str) -> bool:
    """Return whether a project directory exists."""
    return resolve_project_path(project_id).is_dir()


def write_project_state(project: ProjectState) -> None:
    """Persist project state to project.json."""
    project_path = resolve_project_path(project.project_id)
    _safe_write_text(
        project_path / "project.json",
        project.model_dump_json(indent=2),
    )


def read_project_state(project_id: str) -> ProjectState:
    """Read project state from project.json."""
    project_path = resolve_project_path(project_id)
    try:
        content = (project_path / "project.json").read_text(encoding="utf-8")
        return ProjectState.model_validate_json(content)
    except (OSError, ValidationError, ValueError) as error:
        raise ProjectStorageError(f"Could not read project '{project_id}'.") from error


def write_brief_markdown(project: ProjectState, markdown: str) -> None:
    """Persist a project brief Markdown document."""
    project_path = resolve_project_path(project.project_id)
    brief_path = _resolve_relative_document_path(
        project_path, project.document_paths.brief
    )
    _safe_write_text(brief_path, markdown)


def read_brief_markdown(project: ProjectState) -> str:
    """Read the project brief Markdown document."""
    project_path = resolve_project_path(project.project_id)
    brief_path = _resolve_relative_document_path(
        project_path, project.document_paths.brief
    )
    try:
        return brief_path.read_text(encoding="utf-8")
    except OSError as error:
        raise ProjectStorageError("Could not read project brief.") from error


def read_registry() -> ProjectRegistry:
    """Read the project registry, treating a missing registry as empty."""
    registry_path = get_registry_path()
    if not registry_path.exists():
        return ProjectRegistry()
    try:
        return ProjectRegistry.model_validate_json(
            registry_path.read_text(encoding="utf-8")
        )
    except (OSError, ValidationError, ValueError) as error:
        raise ProjectStorageError("Could not read project registry.") from error


def write_registry(registry: ProjectRegistry) -> None:
    """Persist the project registry."""
    _safe_write_text(get_registry_path(), registry.model_dump_json(indent=2))


def upsert_registry_entry(entry: ProjectRegistryEntry) -> None:
    """Create or update a registry entry."""
    registry = read_registry()
    entries = [
        item for item in registry.projects if item.project_id != entry.project_id
    ]
    entries.append(entry)
    write_registry(ProjectRegistry(projects=entries))


def read_registry_entries_lenient() -> tuple[
    list[ProjectRegistryEntry], list[ProjectIssue]
]:
    """Read registry entries while preserving valid entries when possible."""
    registry_path = get_registry_path()
    if not registry_path.exists():
        return [], []
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [], [
            ProjectIssue(
                message=f"Registry could not be read: {error.__class__.__name__}."
            )
        ]

    raw_projects = payload.get("projects", []) if isinstance(payload, dict) else []
    entries: list[ProjectRegistryEntry] = []
    issues: list[ProjectIssue] = []
    if not isinstance(raw_projects, list):
        return [], [ProjectIssue(message="Registry projects field is invalid.")]

    for raw_entry in raw_projects:
        try:
            entry = ProjectRegistryEntry.model_validate(raw_entry)
        except ValidationError:
            issues.append(
                ProjectIssue(message="Registry contains an invalid project entry.")
            )
            continue
        try:
            if not project_exists(entry.project_id):
                issues.append(
                    ProjectIssue(
                        project_id=entry.project_id,
                        message=f"Project directory is missing for {entry.title}.",
                    )
                )
        except ValueError:
            issues.append(
                ProjectIssue(
                    project_id=entry.project_id,
                    message="Registry contains an unsafe project ID.",
                )
            )
            continue
        entries.append(entry)
    return entries, issues


def _resolve_relative_document_path(project_path: Path, relative_path: str) -> Path:
    path = (project_path / relative_path).resolve()
    project_root = project_path.resolve()
    if project_root not in path.parents:
        raise ProjectStorageError("Document path escaped project workspace.")
    return path


def _safe_write_text(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        temp_path.write_text(content, encoding="utf-8")
        temp_path.replace(path)
    except OSError as error:
        raise ProjectStorageError(f"Could not write {path.name}.") from error
