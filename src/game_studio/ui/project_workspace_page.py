"""Streamlit project workspace page."""

import json

import streamlit as st
from pydantic import ValidationError

from game_studio.domain.director import (
    DirectorWorkflowStatus,
    ExecutionState,
    RuntimeTaskStatus,
    WorkTaskRegistry,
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
from game_studio.domain.visual_assets import AssetTaskStatus
from game_studio.services.asset_production_debug import (
    insert_asset_production_before_code_generation,
)
from game_studio.services.asset_production_workflow import (
    approve_asset_candidate,
    read_asset_manifest,
    request_asset_regeneration,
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
    project_binary_exists,
    project_document_exists,
    read_project_binary,
    read_project_document,
)
from game_studio.services.project_workflow import (
    approve_project_brief,
    open_project,
    revise_project_brief,
)
from game_studio.services.visual_reference_workflow import (
    approve_visual_reference_candidate,
    read_visual_reference_state,
)
from game_studio.services.work_task_dispatch import (
    execute_active_work_task,
    rerun_work_task,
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
        elif selected_type == "image" and selected_path is not None:
            _render_image_document(project, selected_path)
        elif selected_type == "code" and selected_path is not None:
            _render_code_document(project, selected_path)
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
            if st.button("Debug: Insert Asset Production Before Game Generation"):
                with st.spinner(
                    "Inserting asset production into the production queue..."
                ):
                    updated = insert_asset_production_before_code_generation(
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


def _render_image_document(project, relative_path: str) -> None:  # noqa: ANN001
    try:
        st.image(read_project_binary(project, relative_path))
    except ProjectStorageError:
        st.warning("Image could not be read.")


def _render_code_document(project, relative_path: str) -> None:  # noqa: ANN001
    try:
        content = read_project_document(project, relative_path)
    except ProjectStorageError:
        st.warning("File could not be read.")
        return
    st.code(content, language=_code_language(relative_path))


def _document_options(
    project,  # noqa: ANN001
    production_plan_json: str | None,
) -> dict[str, tuple[str, str | None]]:
    options: dict[str, tuple[str, str | None]] = {
        "Project brief": ("project_brief", None),
    }
    if production_plan_json is not None:
        options["Production plan"] = ("production_plan", None)
    try:
        reference_image_exists = project_binary_exists(
            project,
            "studio/reference-image/reference-image.png",
        )
    except (AttributeError, ProjectStorageError):
        reference_image_exists = False
    if reference_image_exists:
        options["Reference image"] = (
            "image",
            "studio/reference-image/reference-image.png",
        )
    try:
        visual_reference_exists = project_binary_exists(
            project,
            "studio/visual-reference.png",
        )
    except (AttributeError, ProjectStorageError):
        visual_reference_exists = False
    if visual_reference_exists:
        options["visual-reference.png"] = ("image", "studio/visual-reference.png")
    try:
        if project_document_exists(project, "studio/asset-manifest.json"):
            options["Asset manifest"] = ("json", "studio/asset-manifest.json")
            manifest = read_asset_manifest(project)
            for asset in manifest.assets:
                if asset.approved_path:
                    options[f"{asset.id}: {asset.name}"] = (
                        "image",
                        asset.approved_path,
                    )
                if (
                    asset.status is AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW
                    and asset.latest_candidate_path
                ):
                    options[f"{asset.id}: latest candidate"] = (
                        "image",
                        asset.latest_candidate_path,
                    )
    except (AttributeError, ProjectStorageError):
        pass
    for output_file in _generated_document_outputs(project):
        output_path = _displayable_output_path(output_file)
        if output_file.endswith(".png"):
            document_type = "image"
        elif output_file.endswith((".html", ".css", ".js")):
            document_type = "code"
        else:
            document_type = "json" if output_file.endswith(".json") else "markdown"
        options[output_file] = (document_type, output_path)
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
    if output_file.startswith("repository/"):
        return output_file.endswith((".md", ".html", ".css", ".js", ".png"))
    if output_file.startswith("reference-image/"):
        return output_file.endswith((".md", ".json", ".png"))
    return output_file.endswith((".md", ".json", ".png"))


def _displayable_output_path(output_file: str) -> str:
    if output_file.startswith("repository/"):
        return output_file
    return f"studio/{output_file}"


def _code_language(relative_path: str) -> str:
    if relative_path.endswith(".html"):
        return "html"
    if relative_path.endswith(".css"):
        return "css"
    if relative_path.endswith(".js"):
        return "javascript"
    return "text"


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
                if active_entry.assigned_capability == "visual_reference_workflow":
                    _render_visual_reference_controls(project, active_entry)
                if active_entry.assigned_capability == "asset_production_workflow":
                    _render_asset_production_controls(project, active_entry)
                block_reason = _work_task_execution_block_reason(
                    execution_state,
                    active_entry,
                )
                if block_reason is not None:
                    st.caption(block_reason)
                if st.button("Execute Work Task", disabled=block_reason is not None):
                    with st.spinner("Executing active work task..."):
                        updated = execute_active_work_task(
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
        if registry.tasks:
            _render_stored_work_tasks(project, execution_state, registry)


def _render_stored_work_tasks(
    project,  # noqa: ANN001
    execution_state: ExecutionState | None,
    registry: WorkTaskRegistry,
) -> None:
    st.markdown("#### Stored work tasks")
    for entry in registry.tasks:
        title = _stored_work_task_title(project, entry)
        with st.expander(
            f"{entry.id}: {title} ({entry.status.value})",
            expanded=False,
        ):
            st.write(f"Assigned capability: {entry.assigned_capability}")
            st.write(f"Source production task: {entry.source_task_id}")
            st.caption(entry.task_file)
            if entry.output_files:
                st.write("Outputs: " + ", ".join(entry.output_files))
            if entry.last_error:
                st.warning(entry.last_error)
            block_reason = _work_task_rerun_block_reason(
                execution_state,
                registry,
                entry,
            )
            if block_reason is not None:
                st.caption(block_reason)
            if st.button(
                "Rerun Task",
                key=f"rerun-{entry.id}",
                disabled=block_reason is not None,
            ):
                with st.spinner(f"Rerunning {entry.id}..."):
                    updated = rerun_work_task(
                        project.project_id,
                        entry.id,
                        model_selection=get_model_selection_state(),
                    )
                for message in updated.messages:
                    _render_message(message)
                if (
                    updated.success
                    or updated.status is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
                ):
                    refresh_project_navigation_cache()
                    st.rerun()


def _stored_work_task_title(
    project,  # noqa: ANN001
    entry: WorkTaskRegistryEntry,
) -> str:
    try:
        work_task = WorkTaskSpec.model_validate_json(
            read_project_document(project, entry.task_file)
        )
        return work_task.title
    except (ProjectStorageError, ValidationError):
        return entry.source_task_id


def _render_visual_reference_controls(
    project,  # noqa: ANN001
    active_entry: WorkTaskRegistryEntry,
) -> None:
    try:
        state = read_visual_reference_state(project)
    except ProjectStorageError:
        return
    st.write(f"Visual reference status: {state.status.value}")
    st.write(f"Image model: {state.image_model}")
    st.write(f"Attempts: {state.attempts}")
    if state.last_error:
        st.warning(state.last_error)
    if state.latest_candidate_path:
        try:
            st.image(read_project_binary(project, state.latest_candidate_path))
        except ProjectStorageError:
            st.warning("Latest visual reference candidate could not be read.")
    if (
        active_entry.status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
        and state.latest_candidate_path
    ):
        correction = st.text_area("Visual reference correction")
        if st.button("Approve Visual Reference"):
            updated = approve_visual_reference_candidate(
                project.project_id,
                work_task_id=active_entry.id,
                human_correction_prompt=correction or None,
                model_selection=get_model_selection_state(),
            )
            for message in updated.messages:
                _render_message(message)
            if updated.success:
                refresh_project_navigation_cache()
                st.rerun()


def _render_asset_production_controls(
    project,  # noqa: ANN001
    active_entry: WorkTaskRegistryEntry,
) -> None:
    try:
        manifest = read_asset_manifest(project)
    except ProjectStorageError:
        return
    st.write(f"Asset manifest status: {manifest.status.value}")
    st.write(f"Assets: {len(manifest.assets)}")
    current = next(
        (
            asset
            for asset in manifest.assets
            if asset.status
            in {
                AssetTaskStatus.PENDING,
                AssetTaskStatus.IN_PROGRESS,
                AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW,
            }
        ),
        None,
    )
    if current is None:
        return
    st.write(f"Current asset: {current.id} - {current.name}")
    st.write(f"Type: {current.type.value}")
    st.write(f"Output: {current.output_path}")
    st.write(f"Attempts: {current.attempts}")
    if current.last_qa_result is not None:
        st.write(f"Last QA: {current.last_qa_result.verdict.value}")
        st.caption(current.last_qa_result.summary)
        for finding in current.last_qa_result.findings:
            st.caption(f"{finding.severity.value}: {finding.message}")
    if current.latest_candidate_path:
        try:
            st.image(read_project_binary(project, current.latest_candidate_path))
        except ProjectStorageError:
            st.warning("Latest asset candidate could not be read.")
    if (
        active_entry.status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
        and current.status is AssetTaskStatus.WAITING_FOR_HUMAN_REVIEW
    ):
        correction = st.text_area(
            "Asset correction",
            key=f"asset-correction-{current.id}",
        )
        approve, regenerate = st.columns(2)
        with approve:
            if st.button("Approve Asset Candidate"):
                updated = approve_asset_candidate(
                    project.project_id,
                    work_task_id=active_entry.id,
                    human_correction_prompt=correction or None,
                    model_selection=get_model_selection_state(),
                )
                for message in updated.messages:
                    _render_message(message)
                if updated.success:
                    refresh_project_navigation_cache()
                    st.rerun()
        with regenerate:
            if st.button("Regenerate Asset"):
                updated = request_asset_regeneration(
                    project.project_id,
                    work_task_id=active_entry.id,
                    human_correction_prompt=correction or "Regenerate this asset.",
                )
                for message in updated.messages:
                    _render_message(message)
                if updated.success:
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


def _work_task_rerun_block_reason(
    execution_state: ExecutionState | None,
    registry: WorkTaskRegistry,
    entry: WorkTaskRegistryEntry,
) -> str | None:
    if execution_state is None:
        return "Director state is missing."
    if execution_state.paused:
        return "Director is paused. Resume production before rerunning work."
    active_entry = _find_registry_entry(registry, execution_state.active_work_task_id)
    if (
        active_entry is not None
        and active_entry.id != entry.id
        and active_entry.status is RuntimeTaskStatus.IN_PROGRESS
    ):
        return "A different work task is currently running."
    if entry.status is not RuntimeTaskStatus.COMPLETED:
        return "Only completed work tasks can be rerun."
    return None


def _find_registry_entry(
    registry: WorkTaskRegistry,
    work_task_id: str | None,
) -> WorkTaskRegistryEntry | None:
    if work_task_id is None:
        return None
    for candidate in registry.tasks:
        if candidate.id == work_task_id:
            return candidate
    return None
