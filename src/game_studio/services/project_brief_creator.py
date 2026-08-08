"""Project Brief Creator intake service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import ValidationError

from game_studio.domain.llm import ModelProfile
from game_studio.domain.project import (
    MessageSource,
    MessageType,
    ProjectBriefCreatorResult,
    UserMessage,
)
from game_studio.services.llm import get_model
from game_studio.services.prompts import load_prompt


class StructuredModel(Protocol):
    """Minimal structured model protocol used by the Project Brief Creator."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class ProjectBriefCreatorModel(Protocol):
    """Minimal chat model protocol used by the Project Brief Creator."""

    def with_structured_output(
        self,
        schema: type[ProjectBriefCreatorResult],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


ProjectBriefCreatorCallable = Callable[
    [
        str,
        ProjectBriefCreatorResult | None,
        list[str],
        str | None,
    ],
    ProjectBriefCreatorResult,
]


class ProjectBriefCreatorError(RuntimeError):
    """Raised when the brief creator cannot produce a valid structured result."""


def run_project_brief_creator(
    original_request: str,
    current_result: ProjectBriefCreatorResult | None = None,
    previous_feedback: list[str] | None = None,
    new_feedback: str | None = None,
    model_factory: Callable[[ModelProfile], ProjectBriefCreatorModel] | None = None,
) -> ProjectBriefCreatorResult:
    """Invoke the Project Brief Creator with structured output."""
    model = (
        model_factory(ModelProfile.STANDARD)
        if model_factory
        else get_model(ModelProfile.STANDARD)
    )
    structured_model = model.with_structured_output(
        ProjectBriefCreatorResult,
        method="json_schema",
    )
    response = structured_model.invoke(
        build_project_brief_creator_input(
            original_request=original_request,
            current_result=current_result,
            previous_feedback=previous_feedback or [],
            new_feedback=new_feedback,
        )
    )
    try:
        return ProjectBriefCreatorResult.model_validate(response)
    except ValidationError as error:
        raise ProjectBriefCreatorError(
            "Project Brief Creator returned invalid structured output."
        ) from error


def build_project_brief_creator_input(
    *,
    original_request: str,
    current_result: ProjectBriefCreatorResult | None,
    previous_feedback: list[str],
    new_feedback: str | None,
) -> str:
    """Build the bounded Project Brief Creator request payload."""
    parts = [
        load_prompt("project_brief_creator.md"),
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


def project_brief_creator_error_message(text: str) -> UserMessage:
    """Create a sanitized Project Brief Creator error message."""
    return UserMessage(
        source=MessageSource.PROJECT_BRIEF_CREATOR,
        type=MessageType.ERROR,
        text=text,
    )
