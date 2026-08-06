"""Project workspace and intake configuration."""

from pathlib import Path

PROJECTS_ROOT = Path("workspaces/projects")
PROJECT_REGISTRY_PATH = Path("workspaces/projects.json")

PROJECT_ID_PREFIX = "prj_"
PROJECT_ID_PATTERN = r"^prj_[a-f0-9]{32}$"

MIN_GAME_REQUEST_LENGTH = 20
MAX_GAME_REQUEST_LENGTH = 4000
MAX_FEEDBACK_LENGTH = 2000
MAX_BRIEF_REVISION_ATTEMPTS = 3
