"""Controlled persistence for work-task output artifacts."""

import json
import re

from game_studio.domain.director import WorkTaskSpec
from game_studio.domain.project import ProjectState
from game_studio.services.project_storage import write_project_document


class WorkTaskOutputError(RuntimeError):
    """Raised when a work-task output cannot be safely persisted."""


def validate_expected_outputs(work_task: WorkTaskSpec) -> None:
    """Validate analytical-agent output support for this milestone."""
    if len(work_task.expected_outputs) != 1:
        raise WorkTaskOutputError(
            "Analytical work-task execution supports exactly one expected output."
        )
    output_name = work_task.expected_outputs[0]
    _validate_artifact_name(output_name)
    if not _is_supported_output_extension(output_name):
        raise WorkTaskOutputError(
            "Analytical work-task output must be Markdown or JSON."
        )


def persist_expected_output(
    project: ProjectState,
    work_task: WorkTaskSpec,
    artifact_content: str,
) -> list[str]:
    """Persist generated artifact content to controlled project paths."""
    validate_expected_outputs(work_task)
    output_name = work_task.expected_outputs[0]
    content = (
        _render_json_artifact(artifact_content)
        if output_name.endswith(".json")
        else artifact_content
    )
    write_project_document(project, f"studio/{output_name}", content)
    return [output_name]


def _render_json_artifact(artifact_content: str) -> str:
    try:
        payload = json.loads(artifact_content)
    except json.JSONDecodeError as error:
        raise WorkTaskOutputError("JSON work-task output is not valid JSON.") from error
    return json.dumps(payload, indent=2)


def _is_supported_output_extension(output_name: str) -> bool:
    return output_name.endswith(".md") or output_name.endswith(".json")


def _validate_artifact_name(name: str) -> None:
    if name in {"", ".", ".."}:
        raise WorkTaskOutputError("Output artifact name is invalid.")
    if "/" in name or "\\" in name:
        raise WorkTaskOutputError("Output artifact must not contain path separators.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise WorkTaskOutputError("Output artifact contains unsupported characters.")
