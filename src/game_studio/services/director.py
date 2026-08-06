"""Director intake service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import ValidationError

from game_studio.domain.llm import ModelProfile
from game_studio.domain.project import (
    DirectorBriefResult,
    MessageSource,
    MessageType,
    UserMessage,
)
from game_studio.services.llm import get_model
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol used by the Director."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class DirectorModel(Protocol):
    """Minimal chat model protocol used by the Director."""

    def with_structured_output(
        self,
        schema: type[DirectorBriefResult],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


DirectorCallable = Callable[
    [str, DirectorBriefResult | None, list[str], str | None], DirectorBriefResult
]


class DirectorError(RuntimeError):
    """Raised when the Director cannot produce a valid structured result."""


def run_director(
    original_request: str,
    current_result: DirectorBriefResult | None = None,
    previous_feedback: list[str] | None = None,
    new_feedback: str | None = None,
    model_factory: Callable[[ModelProfile], DirectorModel] | None = None,
) -> DirectorBriefResult:
    """Invoke the Director with structured output."""
    model = (
        model_factory(ModelProfile.STANDARD)
        if model_factory
        else get_model(ModelProfile.STANDARD)
    )
    structured_model = model.with_structured_output(
        DirectorBriefResult,
        method="json_schema",
    )
    response = structured_model.invoke(
        build_director_input(
            original_request=original_request,
            current_result=current_result,
            previous_feedback=previous_feedback or [],
            new_feedback=new_feedback,
        )
    )
    try:
        return DirectorBriefResult.model_validate(response)
    except ValidationError as error:
        raise DirectorError("Director returned invalid structured output.") from error


def build_director_input(
    *,
    original_request: str,
    current_result: DirectorBriefResult | None,
    previous_feedback: list[str],
    new_feedback: str | None,
) -> str:
    """Build the bounded Director request payload."""
    parts = [
        load_prompt("director.md"),
        "Original user request:",
        original_request.strip(),
    ]
    if current_result is not None:
        parts.extend(
            [
                "Current structured brief:",
                current_result.model_dump_json(indent=2),
            ]
        )
    if previous_feedback:
        parts.extend(
            [
                "Previous user feedback:",
                "\n".join(f"- {item}" for item in previous_feedback),
            ]
        )
    if new_feedback:
        parts.extend(["New user feedback:", new_feedback.strip()])
    return "\n\n".join(parts)


def director_error_message(text: str) -> UserMessage:
    """Create a sanitized Director error message."""
    return UserMessage(
        source=MessageSource.DIRECTOR,
        type=MessageType.ERROR,
        text=text,
    )
