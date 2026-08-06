"""Deterministic project intake validation."""

from pydantic import BaseModel

from game_studio.config.project import (
    MAX_FEEDBACK_LENGTH,
    MAX_GAME_REQUEST_LENGTH,
    MIN_GAME_REQUEST_LENGTH,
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
