"""Deterministic prompt and context builder for work-task execution."""

import re
from collections.abc import Callable

from pydantic import BaseModel, Field

from game_studio.config.project import WORK_TASK_CONTEXT_SUMMARY_THRESHOLD_CHARS
from game_studio.domain.capabilities import CapabilityDefinition
from game_studio.domain.director import (
    ContextArtifact,
    ContextSummary,
    SelectedTaskContext,
    WorkTaskReviewResult,
    WorkTaskSpec,
)
from game_studio.domain.project import ProjectState
from game_studio.services.context_summarizer import run_context_summarizer_for_work_task
from game_studio.services.project_storage import (
    ProjectStorageError,
    project_binary_exists,
    read_project_document,
)

ContextSummarizerCallable = Callable[
    [SelectedTaskContext, WorkTaskSpec],
    ContextSummary,
]


class PreparedExecutionContext(BaseModel):
    """Prepared project context for capability execution."""

    selected_context: SelectedTaskContext
    context_size: int = Field(ge=0)
    context_text: str
    used_summary: bool = False
    messages: list[str] = Field(default_factory=list)


class WorkTaskPromptBuilderError(RuntimeError):
    """Raised when work-task prompt context cannot be prepared."""


def prepare_execution_context(
    *,
    project: ProjectState,
    work_task: WorkTaskSpec,
    capability: CapabilityDefinition,
    threshold_chars: int = WORK_TASK_CONTEXT_SUMMARY_THRESHOLD_CHARS,
    summarizer: ContextSummarizerCallable | None = None,
) -> PreparedExecutionContext:
    """Load work-task inputs and optionally summarize large context."""
    artifacts = _load_required_artifacts(project, work_task)
    selected_context = SelectedTaskContext(
        production_task_id=work_task.source_task_id,
        production_task_name=work_task.title,
        assigned_capability=capability.name,
        capability_description=capability.description,
        project_brief_markdown=_artifact_content(artifacts, "project-brief.md"),
        artifacts=artifacts,
    )
    context_size = sum(len(artifact.content) for artifact in artifacts)
    messages = [
        "Loaded task context: " + ", ".join(artifact.name for artifact in artifacts),
        f"Selected context is {context_size} characters.",
    ]
    if context_size <= threshold_chars:
        return PreparedExecutionContext(
            selected_context=selected_context,
            context_size=context_size,
            context_text=_render_artifacts(artifacts),
            messages=messages,
        )

    messages.append(
        f"Selected context is {context_size} characters. "
        "Compressing context before execution..."
    )
    summary = (
        summarizer(selected_context, work_task)
        if summarizer
        else run_context_summarizer_for_work_task(
            selected_context=selected_context,
            work_task=work_task,
        )
    )
    messages.append("Context compressed successfully.")
    return PreparedExecutionContext(
        selected_context=selected_context,
        context_size=context_size,
        context_text=summary.model_dump_json(indent=2),
        used_summary=True,
        messages=messages,
    )


def build_capability_prompt(
    *,
    capability_instructions: str,
    work_task: WorkTaskSpec,
    prepared_context: PreparedExecutionContext,
    previous_result: str | None = None,
    review_result: WorkTaskReviewResult | None = None,
) -> str:
    """Compose one deterministic target-agent prompt."""
    parts = [
        "CAPABILITY INSTRUCTIONS",
        capability_instructions.strip(),
        "WORK TASK",
        work_task.model_dump_json(indent=2),
        "PROJECT CONTEXT",
        prepared_context.context_text,
    ]
    if previous_result is not None:
        parts.extend(["PREVIOUS GENERATED RESULT", previous_result])
    if review_result is not None:
        parts.extend(["REVIEW FINDINGS", review_result.model_dump_json(indent=2)])
    return "\n\n".join(parts)


def _load_required_artifacts(
    project: ProjectState,
    work_task: WorkTaskSpec,
) -> list[ContextArtifact]:
    artifacts: list[ContextArtifact] = []
    for artifact_name in work_task.required_inputs:
        _validate_artifact_name(artifact_name)
        path = f"studio/{artifact_name}"
        if _is_binary_artifact(artifact_name):
            try:
                if not project_binary_exists(project, path):
                    raise WorkTaskPromptBuilderError(
                        f"Required input is missing: {artifact_name}."
                    )
                content = f"{artifact_name} exists at {path}."
            except ProjectStorageError as error:
                raise WorkTaskPromptBuilderError(
                    f"Required input is missing: {artifact_name}."
                ) from error
        else:
            try:
                content = read_project_document(project, path)
            except ProjectStorageError as error:
                raise WorkTaskPromptBuilderError(
                    f"Required input is missing: {artifact_name}."
                ) from error
        artifacts.append(
            ContextArtifact(name=artifact_name, path=path, content=content)
        )
    return artifacts


def _artifact_content(artifacts: list[ContextArtifact], name: str) -> str:
    for artifact in artifacts:
        if artifact.name == name:
            return artifact.content
    return artifacts[0].content if artifacts else "No project context loaded."


def _render_artifacts(artifacts: list[ContextArtifact]) -> str:
    if not artifacts:
        return "No project context loaded."
    return "\n\n".join(
        [f"Artifact: {artifact.name}\n\n{artifact.content}" for artifact in artifacts]
    )


def _validate_artifact_name(name: str) -> None:
    if name in {"", ".", ".."}:
        raise WorkTaskPromptBuilderError("Artifact name is invalid.")
    if "/" in name or "\\" in name:
        raise WorkTaskPromptBuilderError("Artifact name must not contain separators.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise WorkTaskPromptBuilderError(
            "Artifact name contains unsupported characters."
        )


def _is_binary_artifact(name: str) -> bool:
    return name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
