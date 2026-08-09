"""Streamlit project workspace page."""

import streamlit as st
from pydantic import ValidationError

from game_studio.domain.director import WorkTaskSpec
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

    document, messages = st.columns([1, 3])
    with document:
        st.subheader("Documents")
        document_options = ["Project brief"]
        if result.production_plan_json is not None:
            document_options.append("Production plan")
        selected_document = st.radio(
            "Document", document_options, label_visibility="collapsed"
        )
    with messages:
        st.subheader("Selected document")
        if selected_document == "Production plan":
            _render_production_plan(result.production_plan_json)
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
                st.caption(active_entry.task_file)
                try:
                    work_task = WorkTaskSpec.model_validate_json(
                        read_project_document(project, active_entry.task_file)
                    )
                    st.json(work_task.model_dump(mode="json"))
                except (ProjectStorageError, ValidationError):
                    st.warning("Work-task document could not be read.")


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
