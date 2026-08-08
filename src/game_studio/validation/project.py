"""Deterministic project intake validation."""

import re

from pydantic import BaseModel

from game_studio.config.project import (
    MAX_FEEDBACK_LENGTH,
    MAX_GAME_REQUEST_LENGTH,
    MAX_PROJECT_NAME_LENGTH,
    MIN_GAME_REQUEST_LENGTH,
    MIN_PROJECT_NAME_LENGTH,
)


class ValidationResult(BaseModel):
    """Result of validating user-provided project input."""

    valid: bool
    message: str | None = None


def validate_initial_request(request: str) -> ValidationResult:
    """Validate a new project request before any LLM call."""
    normalized = request.strip()
    if not normalized:
        return ValidationResult(
            valid=False, message="Describe the game before submitting."
        )
    if len(normalized) < MIN_GAME_REQUEST_LENGTH:
        return ValidationResult(
            valid=False,
            message=(
                f"Describe the game in at least {MIN_GAME_REQUEST_LENGTH} characters."
            ),
        )
    if len(normalized) > MAX_GAME_REQUEST_LENGTH:
        return ValidationResult(
            valid=False,
            message=(
                f"Keep the game request under {MAX_GAME_REQUEST_LENGTH} characters."
            ),
        )
    return ValidationResult(valid=True)


def normalize_project_directory_name(project_name: str) -> str:
    """Normalize a user project name for filesystem directory use."""
    trimmed = project_name.strip()
    spaced = re.sub(r"\s+", "_", trimmed)
    normalized = re.sub(r"[^A-Za-z0-9_-]", "", spaced)
    return normalized.strip("._")


def validate_project_name(project_name: str) -> ValidationResult:
    """Validate a user-provided project display name."""
    normalized = project_name.strip()
    if not normalized:
        return ValidationResult(valid=False, message="Project name is required.")
    if len(normalized) < MIN_PROJECT_NAME_LENGTH:
        return ValidationResult(valid=False, message="Project name is too short.")
    if len(normalized) > MAX_PROJECT_NAME_LENGTH:
        return ValidationResult(
            valid=False,
            message=(
                f"Keep the project name under {MAX_PROJECT_NAME_LENGTH} characters."
            ),
        )
    directory_name = normalize_project_directory_name(project_name)
    if not directory_name:
        return ValidationResult(
            valid=False,
            message="Project name must contain letters, numbers, spaces, _ or -.",
        )
    if directory_name in {".", ".."}:
        return ValidationResult(valid=False, message="Project name is not safe.")
    return ValidationResult(valid=True)


def validate_feedback(feedback: str) -> ValidationResult:
    """Validate brief clarification feedback before any LLM call."""
    normalized = feedback.strip()
    if not normalized:
        return ValidationResult(valid=False, message="Add feedback before submitting.")
    if len(normalized) > MAX_FEEDBACK_LENGTH:
        return ValidationResult(
            valid=False,
            message=f"Keep feedback under {MAX_FEEDBACK_LENGTH} characters.",
        )
    return ValidationResult(valid=True)
