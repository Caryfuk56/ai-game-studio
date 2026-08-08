"""Project navigation data built from the persistent registry."""

from datetime import datetime

from pydantic import BaseModel

from game_studio.domain.project import ProjectRegistryEntry, ProjectStage
from game_studio.services.project_workflow import list_projects


class ProjectNavigationEntry(BaseModel):
    """Lightweight project entry for UI navigation."""

    project_id: str
    label: str
    current_stage: ProjectStage
    updated_at: datetime


def build_project_navigation_entries() -> list[ProjectNavigationEntry]:
    """Build project navigation entries from persisted registry metadata."""
    result = list_projects()
    entries = sorted(result.entries, key=lambda item: item.updated_at, reverse=True)
    return [_navigation_entry(entry) for entry in entries]


def _navigation_entry(entry: ProjectRegistryEntry) -> ProjectNavigationEntry:
    label = entry.title.strip() or entry.project_id
    return ProjectNavigationEntry(
        project_id=entry.project_id,
        label=label,
        current_stage=entry.current_stage,
        updated_at=entry.updated_at,
    )
