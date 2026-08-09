"""Streamlit project workspace page."""

import json

import streamlit as st
from pydantic import ValidationError

from game_studio.domain.director import (
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskRegistryEntry,
    WorkTaskSpec,
)
from game_studio.domain.production_plan import (
    ProductionPlanApprovalStatus,
    ProductionPlanDocument,
)
from game_studio.domain.project import (
    BriefAnalysisStatus,
    BriefApprovalStatus,
    MessageType,
)
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
)
from game_studio.services.production_planning_workflow import (
    approve_production_plan,
    start_production_planning,
)
from game_studio.services.project_storage import (
    ProjectStorageError,
    read_project_document,
)
from game_studio.services.project_workflow import (
    approve_project_brief,
    open_project,
    revise_project_brief,
)
from game_studio.services.work_task_execution import execute_work_task
from game_studio.ui.session import (
    get_model_selection_state,
    get_open_project_id,
    refresh_project_navigation_cache,
)


def render_project_workspace_page() -> None:
    """Render the selected project workspace."""
    project_id = get_open_project_id()
    if project_id is None:
        st.title("Project Workspace")
        st.info("Open a project from the Projects page.")
        return

    result = open_project(project_id)
    if not result.success or result.project is None:
        st.title("Project Workspace")
        for message in result.messages:
            st.error(message.text)
        return

    project = result.project
    st.title(f"Project: {project.title}")
    st.caption(f"Stage: {project.current_stage.value}")
    st.write(f"Analysis: {project.project_brief.analysis_status.value}")
    st.write(f"Approval: {project.project_brief.approval_status.value}")

    document_options = _document_options(project, result.production_plan_json)
    document, messages = st.columns([1, 3])
    with document:
        st.subheader("Documents")
        selected_document = st.radio(
            "Document",
            list(document_options.keys()),
            label_visibility="collapsed",
        )
    with messages:
        st.subheader("Selected document")
        selected_type, selected_path = document_options[selected_document]
        if selected_type == "production_plan":
            _render_production_plan(result.production_plan_json)
        elif selected_type == "json" and selected_path is not None:
            _render_json_document(project, selected_path)
        elif selected_path is not None:
            _render_markdown_document(project, selected_path)
        else:
            st.markdown(result.brief_markdown or "_Project brief not found._")

    st.divider()
    st.subheader("Command / feedback")
    if project.project_brief.approval_status is BriefApprovalStatus.APPROVED:
        st.caption("Brief revision is not available for approved documents.")
        if project.production_plan is None:
            if st.button("Send to Director"):
                with st.spinner("Creating production plan..."):
                    updated = start_production_planning(
                        project.project_id,
                        model_selection=get_model_selection_state(),
                    )
                for message in updated.messages:
                    _render_message(message)
                if updated.success:
                    refresh_project_navigation_cache()
                    st.rerun()
        elif project.production_plan.approval_status == (
            ProductionPlanApprovalStatus.APPROVED.value
        ):
            block_reason = _director_start_block_reason(project)
            if block_reason is not None:
                st.caption(block_reason)
            if st.button("Start Production", disabled=block_reason is not None):
                with st.spinner("Preparing the next production work task..."):
                    updated = start_director_cycle(
                        project.project_id,
                        model_selection=get_model_selection_state(),
                    )
                for message in updated.messages:
                    _render_message(message)
                if updated.success:
                    refresh_project_navigation_cache()
                    st.rerun()
        else:
            if st.button("Approve Production Plan"):
                updated = approve_production_plan(project.project_id)
                for message in updated.messages:
                    _render_message(message)
                if updated.success:
                    refresh_project_navigation_cache()
                    st.rerun()
            st.button("Start Production", disabled=True)
    elif project.project_brief.analysis_status is BriefAnalysisStatus.ACCEPTED:
        if st.button("Accept"):
            updated = approve_project_brief(project.project_id)
            for message in updated.messages:
                _render_message(message)
            if updated.success:
                refresh_project_navigation_cache()
            st.rerun()
        st.button("Send to Director", disabled=True)
    elif (
        project.project_brief.analysis_status is BriefAnalysisStatus.NEEDS_CLARIFICATION
    ):
        feedback = st.text_area("Brief revision feedback")
        if st.button("Submit"):
            updated = revise_project_brief(project.project_id, feedback)
            for message in updated.messages:
                _render_message(message)
            if updated.success:
                refresh_project_navigation_cache()
            st.rerun()
        st.button("Accept", disabled=True)
        st.button("Send to Director", disabled=True)
    else:
        st.caption("Brief revision is not available for the current project status.")
        st.button("Accept", disabled=True)
        st.button("Send to Director", disabled=True)

    st.divider()
    _render_director_state(project)

    st.divider()
    st.subheader("Messages")
    for message in project.messages:
        _render_message(message)


def _render_message(message) -> None:  # noqa: ANN001
    if message.type is MessageType.ERROR:
        st.error(message.text)
    elif message.type is MessageType.WARNING:
        st.warning(message.text)
    elif message.type is MessageType.SUCCESS:
        st.success(message.text)
    else:
        st.info(message.text)


def _render_production_plan(raw_json: str | None) -> None:
    if raw_json is None:
        st.info("No production plan has been created yet.")
        return
    try:
        document = ProductionPlanDocument.model_validate_json(raw_json)
    except (ValidationError, ValueError):
        st.error("Production plan could not be read.")
        return

    st.write(f"Review: {document.review_status.value}")
    st.write(f"Approval: {document.approval_status.value}")
    st.markdown(f"### {document.plan.project.title}")
    st.write(document.plan.project.summary)

    st.markdown("#### Milestones")
    for milestone in document.plan.milestones:
        st.markdown(f"**{milestone.id}: {milestone.name}**")
        st.write(milestone.description)

    st.markdown("#### Tasks")
    for task in document.plan.tasks:
        st.markdown(f"**{task.id}: {task.name}**")
        st.write(task.description)
        st.caption(
            "Capabilities: "
            + ", ".join(task.recommended_capabilities)
            + f" | Status: {task.status.value}"
        )

    if document.review.findings:
        st.markdown("#### Review Findings")
        for finding in document.review.findings:
            st.write(f"{finding.severity.value}: {finding.message}")


def _render_markdown_document(project, relative_path: str) -> None:  # noqa: ANN001
    try:
        st.markdown(read_project_document(project, relative_path))
    except ProjectStorageError:
        st.warning("Document could not be read.")


def _render_json_document(project, relative_path: str) -> None:  # noqa: ANN001
    try:
        content = read_project_document(project, relative_path)
        st.json(json.loads(content))
    except (ProjectStorageError, json.JSONDecodeError):
        st.warning("Document could not be read.")


def _document_options(
    project,  # noqa: ANN001
    production_plan_json: str | None,
) -> dict[str, tuple[str, str | None]]:
    options: dict[str, tuple[str, str | None]] = {
        "Project brief": ("project_brief", None),
    }
    if production_plan_json is not None:
        options["Production plan"] = ("production_plan", None)
    for output_file in _generated_document_outputs(project):
        document_type = "json" if output_file.endswith(".json") else "markdown"
        options[output_file] = (document_type, f"studio/{output_file}")
    return options


def _generated_document_outputs(project) -> list[str]:  # noqa: ANN001
    try:
        registry = read_work_task_registry(project)
    except ProjectStorageError:
        return []
    outputs: list[str] = []
    seen = set()
    for entry in registry.tasks:
        for output_file in entry.output_files:
            if not _is_displayable_output(output_file) or output_file in seen:
                continue
            outputs.append(output_file)
            seen.add(output_file)
    return outputs


def _is_displayable_output(output_file: str) -> bool:
    return output_file.endswith(".md") or output_file.endswith(".json")


def _render_director_state(project) -> None:  # noqa: ANN001
    st.subheader("Director")
    try:
        execution_state = read_execution_state(project)
        registry = read_work_task_registry(project)
    except ProjectStorageError:
        st.error("Director state could not be read.")
        return

    if execution_state is None and not registry.tasks:
        st.info("Production has not started yet.")
        return

    if execution_state is not None:
        st.write(f"Status: {execution_state.workflow_status.value}")
        if execution_state.selected_task_id is not None:
            st.write(f"Selected task: {execution_state.selected_task_id}")
        if execution_state.active_work_task_id is not None:
            st.write(f"Active work task: {execution_state.active_work_task_id}")
            active_entry = next(
                (
                    entry
                    for entry in registry.tasks
                    if entry.id == execution_state.active_work_task_id
                ),
                None,
            )
            if active_entry is not None:
                st.write(f"Assigned capability: {active_entry.assigned_capability}")
                st.write(f"Runtime task state: {active_entry.status.value}")
                st.write(f"Review attempts: {active_entry.review_attempts}")
                if active_entry.output_files:
                    st.write("Outputs: " + ", ".join(active_entry.output_files))
                if active_entry.last_review is not None:
                    st.write(f"Last review: {active_entry.last_review.verdict.value}")
                    for finding in active_entry.last_review.findings:
                        st.caption(f"{finding.severity.value}: {finding.message}")
                st.caption(active_entry.task_file)
                try:
                    work_task = WorkTaskSpec.model_validate_json(
                        read_project_document(project, active_entry.task_file)
                    )
                    st.json(work_task.model_dump(mode="json"))
                except (ProjectStorageError, ValidationError):
                    st.warning("Work-task document could not be read.")
                block_reason = _work_task_execution_block_reason(
                    execution_state,
                    active_entry,
                )
                if block_reason is not None:
                    st.caption(block_reason)
                if st.button("Execute Work Task", disabled=block_reason is not None):
                    with st.spinner("Executing active work task..."):
                        updated = execute_work_task(
                            project.project_id,
                            active_entry.id,
                            model_selection=get_model_selection_state(),
                        )
                    for message in updated.messages:
                        _render_message(message)
                    if (
                        updated.success
                        or updated.status
                        is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
                    ):
                        refresh_project_navigation_cache()
                        st.rerun()


def _director_start_block_reason(project) -> str | None:  # noqa: ANN001
    try:
        execution_state = read_execution_state(project)
    except ProjectStorageError:
        return "Director state could not be read."
    if execution_state is None:
        return None
    if execution_state.paused:
        return "Director is paused. Resume production before scheduling work."
    if execution_state.active_work_task_id is not None:
        return "A work task is already active."
    return None


def _work_task_execution_block_reason(
    execution_state: ExecutionState,
    active_entry: WorkTaskRegistryEntry | None,
) -> str | None:
    if execution_state.paused:
        return "Director is paused. Resume production before executing work."
    if active_entry is None:
        return "No active work task is available."
    if execution_state.active_work_task_id != active_entry.id:
        return "Only the active work task can be executed."
    if active_entry.status not in {
        RuntimeTaskStatus.READY,
        RuntimeTaskStatus.IN_PROGRESS,
    }:
        return f"Work task is {active_entry.status.value}."
    return None
