"""Filesystem storage for project workspaces and registry."""

import json
import re
import shutil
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
from game_studio.services.settings_storage import get_workspace_root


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
    return get_workspace_root()


def get_registry_path() -> Path:
    """Return the configured registry path."""
    return get_workspace_root() / "projects.json"


def validate_project_directory_name(directory_name: str) -> str:
    """Validate a trusted project directory name."""
    if directory_name in {"", ".", ".."}:
        raise ValueError("Project directory name is invalid.")
    if any(separator in directory_name for separator in ("/", "\\")):
        raise ValueError("Project directory name must not contain path separators.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", directory_name):
        raise ValueError("Project directory name contains unsupported characters.")
    return directory_name


def resolve_project_directory_path(directory_name: str) -> Path:
    """Resolve a project directory and ensure it stays under the workspace root."""
    validate_project_directory_name(directory_name)
    root = get_projects_root().resolve()
    path = (root / directory_name).resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"Project path escaped workspace root: {directory_name}.")
    return path


def resolve_project_path(project_id: str) -> Path:
    """Resolve a persisted project path by internal project ID."""
    return _find_project_path_by_id(project_id)


def create_project_workspace(directory_name: str, display_title: str) -> Path:
    """Create a project workspace directory structure."""
    path = resolve_project_directory_path(directory_name)
    if path.exists():
        raise ProjectStorageError(
            f"Project workspace already exists: {directory_name}."
        )
    (path / "studio").mkdir(parents=True, exist_ok=False)
    (path / "repository").mkdir(parents=True, exist_ok=False)
    (path / "logs").mkdir(parents=True, exist_ok=False)
    _safe_write_text(path / ".gitignore", "logs/*\nartifacts/*\n")
    _safe_write_text(
        path / "README.md",
        (
            f"# {display_title.strip() or directory_name}\n\n"
            "This is an Agent Game Studio project workspace.\n\n"
            "Studio documents live in `studio/`. Generated game source will live "
            "in `repository/`.\n"
        ),
    )
    return path


def create_named_project_workspace(
    directory_name: str,
    display_title: str,
) -> tuple[str, Path]:
    """Create a project workspace with a safe user-derived directory name."""
    project_id = generate_project_id()
    return project_id, create_project_workspace(directory_name, display_title)


def delete_project_workspace(directory_name: str) -> None:
    """Delete a project workspace directory after a failed creation attempt."""
    path = resolve_project_directory_path(directory_name)
    root = get_projects_root().resolve()
    if path == root or root not in path.parents:
        raise ProjectStorageError("Refusing to delete outside workspace root.")
    if not path.exists():
        return
    try:
        shutil.rmtree(path)
    except OSError as error:
        raise ProjectStorageError(
            f"Could not clean up project workspace: {directory_name}."
        ) from error


def project_exists(project_id: str) -> bool:
    """Return whether a project directory exists."""
    try:
        return resolve_project_path(project_id).is_dir()
    except ProjectStorageError:
        return False


def read_project_path(project: ProjectState) -> Path:
    """Return the project workspace path for a persisted project."""
    return resolve_project_directory_path(project.directory_name)


def write_project_state(project: ProjectState) -> None:
    """Persist project state to project.json."""
    project_path = read_project_path(project)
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
    write_project_document(project, project.project_brief.path, markdown)


def read_brief_markdown(project: ProjectState) -> str:
    """Read the project brief Markdown document."""
    try:
        return read_project_document(project, project.project_brief.path)
    except ProjectStorageError as error:
        raise ProjectStorageError("Could not read project brief.") from error


def write_production_plan_json(project: ProjectState, content: str) -> None:
    """Persist a production plan JSON document."""
    write_project_document(project, project.document_paths.production_plan, content)


def read_production_plan_json(project: ProjectState) -> str:
    """Read the production plan JSON document."""
    try:
        return read_project_document(project, project.document_paths.production_plan)
    except ProjectStorageError as error:
        raise ProjectStorageError("Could not read production plan.") from error


def write_project_document(
    project: ProjectState,
    relative_path: str,
    content: str,
) -> None:
    """Persist a project document under the project workspace."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    _safe_write_text(document_path, content)


def read_project_document(project: ProjectState, relative_path: str) -> str:
    """Read a project document under the project workspace."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    try:
        return document_path.read_text(encoding="utf-8")
    except OSError as error:
        raise ProjectStorageError("Could not read project document.") from error


def project_document_exists(project: ProjectState, relative_path: str) -> bool:
    """Return whether a project-relative document exists."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    return document_path.is_file()


def delete_project_document(project: ProjectState, relative_path: str) -> None:
    """Delete a generated project document under the project workspace."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    try:
        if document_path.is_file():
            document_path.unlink()
    except OSError as error:
        raise ProjectStorageError("Could not delete project document.") from error


def write_project_binary(
    project: ProjectState,
    relative_path: str,
    content: bytes,
) -> None:
    """Persist a binary artifact under the project workspace."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    _safe_write_bytes(document_path, content)


def read_project_binary(project: ProjectState, relative_path: str) -> bytes:
    """Read a binary artifact under the project workspace."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    try:
        return document_path.read_bytes()
    except OSError as error:
        raise ProjectStorageError("Could not read project binary artifact.") from error


def project_binary_exists(project: ProjectState, relative_path: str) -> bool:
    """Return whether a project-relative binary artifact exists."""
    project_path = read_project_path(project)
    document_path = _resolve_relative_document_path(project_path, relative_path)
    return document_path.is_file()


def write_repository_file(
    project: ProjectState,
    relative_path: str,
    content: str,
) -> None:
    """Persist a trusted text file under the generated game repository."""
    _validate_repository_relative_path(relative_path)
    write_project_document(project, f"repository/{relative_path}", content)


def repository_file_exists(project: ProjectState, relative_path: str) -> bool:
    """Return whether a trusted generated game repository file exists."""
    _validate_repository_relative_path(relative_path)
    return project_document_exists(project, f"repository/{relative_path}")


def append_project_log(project: ProjectState, log_name: str, content: str) -> None:
    """Append a line to a project log file under logs/."""
    if "/" in log_name or "\\" in log_name or log_name in {"", ".", ".."}:
        raise ProjectStorageError("Project log name is invalid.")
    project_path = read_project_path(project)
    log_path = _resolve_relative_document_path(project_path, f"logs/{log_name}")
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(content)
    except OSError as error:
        raise ProjectStorageError(f"Could not write {log_name}.") from error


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


def _find_project_path_by_id(project_id: str) -> Path:
    validate_project_id(project_id)
    registry_path = get_registry_path()
    if registry_path.exists():
        registry = read_registry()
        for entry in registry.projects:
            if entry.project_id == project_id:
                return _resolve_registry_workspace(entry.workspace)

    root = get_projects_root()
    if not root.exists():
        raise ProjectStorageError(f"Project workspace not found: {project_id}.")
    for project_json in root.glob("*/project.json"):
        try:
            project = ProjectState.model_validate_json(
                project_json.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError, ValueError):
            continue
        if project.project_id == project_id:
            return read_project_path(project)
    raise ProjectStorageError(f"Project workspace not found: {project_id}.")


def _resolve_registry_workspace(workspace: str) -> Path:
    root = get_projects_root().resolve()
    path = Path(workspace).resolve()
    if path != root and root not in path.parents:
        raise ProjectStorageError("Registry workspace escaped configured root.")
    return path


def _resolve_relative_document_path(project_path: Path, relative_path: str) -> Path:
    path = (project_path / relative_path).resolve()
    project_root = project_path.resolve()
    if project_root not in path.parents:
        raise ProjectStorageError("Document path escaped project workspace.")
    return path


def _validate_repository_relative_path(relative_path: str) -> None:
    if relative_path in {"", ".", ".."}:
        raise ProjectStorageError("Repository file path is invalid.")
    if "\\" in relative_path:
        raise ProjectStorageError("Repository file path must use '/' separators.")
    parts = relative_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ProjectStorageError("Repository file path contains unsafe segments.")


def _safe_write_text(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        temp_path.write_text(content, encoding="utf-8")
        temp_path.replace(path)
    except OSError as error:
        raise ProjectStorageError(f"Could not write {path.name}.") from error


def _safe_write_bytes(path: Path, content: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        temp_path.write_bytes(content)
        temp_path.replace(path)
    except OSError as error:
        raise ProjectStorageError(f"Could not write {path.name}.") from error
