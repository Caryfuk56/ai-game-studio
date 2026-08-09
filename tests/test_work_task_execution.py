from pathlib import Path

from game_studio.domain.director import (
    CapabilityExecutionArtifactResult,
    DirectorErrorCode,
    DirectorResult,
    DirectorWorkflowStatus,
    RuntimeTaskStatus,
    WorkTaskReviewFinding,
    WorkTaskReviewResult,
    WorkTaskReviewSeverity,
    WorkTaskReviewVerdict,
)
from game_studio.services.capability_execution import CapabilityExecutionError
from game_studio.services.capability_registry import load_capability_registry
from game_studio.services.director import start_director_cycle
from game_studio.services.director_storage import (
    read_execution_state,
    read_work_task_registry,
)
from game_studio.services.project_storage import (
    read_project_document,
    read_project_state,
)
from game_studio.services.work_task_execution import execute_work_task
from tests.test_director_service import (
    create_production_ready_project,
    fake_work_task,
    make_summary,
)


def approved_review() -> WorkTaskReviewResult:
    return WorkTaskReviewResult(
        verdict=WorkTaskReviewVerdict.APPROVED,
        summary="The artifact satisfies the work task.",
        findings=[],
        requested_corrections=[],
    )


def changes_requested_review() -> WorkTaskReviewResult:
    return WorkTaskReviewResult(
        verdict=WorkTaskReviewVerdict.CHANGES_REQUESTED,
        summary="The artifact needs revision.",
        findings=[
            WorkTaskReviewFinding(
                severity=WorkTaskReviewSeverity.MEDIUM,
                message="The win condition is missing.",
                suggested_correction="Add a clear win condition.",
            )
        ],
        requested_corrections=["Add a clear win condition."],
    )


def prepare_active_work_task(monkeypatch, tmp_path):  # noqa: ANN001
    project = create_production_ready_project(monkeypatch, tmp_path)
    started = start_director_cycle(
        project.project_id,
        capability_registry=load_capability_registry(),
        summarizer=lambda selected, task: make_summary(),
        task_writer=fake_work_task,
    )
    assert started.success is True
    return started.project


def test_execute_work_task_completes_and_prepares_next_unblocked_task(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    project_path = Path(tmp_path) / project.directory_name
    plan_path = project_path / "studio" / "production-plan.json"
    before_plan = plan_path.read_text(encoding="utf-8")
    agent_prompts = []

    def agent_runner(prompt, capability, work_task):  # noqa: ANN001
        agent_prompts.append(prompt)
        return CapabilityExecutionArtifactResult(
            artifact_markdown="# Game Design\n\nWin by harvesting five moon fruits.",
            summary="Created a complete game design.",
            warnings=[],
        )

    def director_continuation(project_id: str):
        return start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: make_summary(),
            task_writer=fake_work_task,
        )

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=agent_runner,
        reviewer=lambda work_task, capability, context, artifact: approved_review(),
        director_runner=director_continuation,
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is True
    assert plan_path.read_text(encoding="utf-8") == before_plan
    assert read_project_document(project, "studio/game-design.md").startswith(
        "# Game Design"
    )
    assert len(agent_prompts) == 1
    assert registry.tasks[0].id == "WT-001"
    assert registry.tasks[0].status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[0].output_files == ["game-design.md"]
    assert registry.tasks[0].review_attempts == 1
    assert registry.tasks[1].id == "WT-002"
    assert registry.tasks[1].source_task_id == "T02"
    assert state is not None
    assert state.task_statuses["T01"] is RuntimeTaskStatus.COMPLETED
    assert state.task_statuses["T02"] is RuntimeTaskStatus.IN_PROGRESS
    assert state.active_work_task_id == "WT-002"
    assert "passed review and completed" in (
        project_path / "studio" / "implementation-diary.md"
    ).read_text(encoding="utf-8")
    assert any("Loaded task context" in message.text for message in result.messages)


def test_execute_task_planner_work_task_persists_json_output(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    first = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (
            CapabilityExecutionArtifactResult(
                artifact_markdown="# Game Design\n\nReady.",
                summary="Created game design.",
                warnings=[],
            )
        ),
        reviewer=lambda work_task, capability, context, artifact: approved_review(),
        director_runner=lambda project_id: start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: make_summary(),
            task_writer=fake_work_task,
        ),
    )
    assert first.success is True
    prompts = []

    result = execute_work_task(
        project.project_id,
        "WT-002",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (
            prompts.append(prompt)
            or CapabilityExecutionArtifactResult(
                artifact_markdown=(
                    '{"tasks":[{"id":"C01","title":"Implement movement",'
                    '"acceptance_criteria":["Movement works."]}]}'
                ),
                summary="Created implementation tasks.",
                warnings=[],
            )
        ),
        reviewer=lambda work_task, capability, context, artifact: approved_review(),
        director_runner=lambda project_id: DirectorResult(
            success=True,
            status=DirectorWorkflowStatus.BLOCKED,
            project_id=project_id,
            messages=[],
        ),
    )

    registry = read_work_task_registry(project)
    assert result.success is True
    assert registry.tasks[1].assigned_capability == "task_planner"
    assert registry.tasks[1].status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[1].output_files == ["implementation-tasks.json"]
    assert "Task Planner" in prompts[0]
    assert '"tasks": [' in read_project_document(
        project,
        "studio/implementation-tasks.json",
    )


def test_execute_work_task_revises_after_review_failure(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    agent_prompts = []
    reviews = [changes_requested_review(), approved_review()]

    def agent_runner(prompt, capability, work_task):  # noqa: ANN001
        agent_prompts.append(prompt)
        body = "Draft without win condition" if len(agent_prompts) == 1 else "Final"
        return CapabilityExecutionArtifactResult(
            artifact_markdown=f"# Game Design\n\n{body}",
            summary="Created a game design.",
            warnings=[],
        )

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=agent_runner,
        reviewer=lambda work_task, capability, context, artifact: reviews.pop(0),
        director_runner=lambda project_id: start_director_cycle(
            project_id,
            capability_registry=load_capability_registry(),
            summarizer=lambda selected, task: make_summary(),
            task_writer=fake_work_task,
        ),
    )

    registry = read_work_task_registry(project)
    assert result.success is True
    assert len(agent_prompts) == 2
    assert "PREVIOUS GENERATED RESULT" in agent_prompts[1]
    assert "Add a clear win condition" in agent_prompts[1]
    assert registry.tasks[0].review_attempts == 2
    assert "Final" in read_project_document(project, "studio/game-design.md")


def test_execute_work_task_waits_for_human_review_after_third_failed_review(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    director_calls = []

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (
            CapabilityExecutionArtifactResult(
                artifact_markdown="# Game Design\n\nStill missing details.",
                summary="Created a draft.",
                warnings=[],
            )
        ),
        reviewer=lambda work_task, capability, context, artifact: (
            changes_requested_review()
        ),
        director_runner=lambda project_id: director_calls.append(project_id),
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is False
    assert result.status is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    assert director_calls == []
    assert registry.tasks[0].status is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
    assert registry.tasks[0].review_attempts == 3
    assert state is not None
    assert state.workflow_status is DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW
    assert state.task_statuses["T01"] is RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW
    assert state.active_work_task_id == "WT-001"


def test_execute_work_task_unknown_capability_fails_before_agent_call(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)
    capability_registry = load_capability_registry().model_copy(
        update={
            "capabilities": [
                capability
                for capability in load_capability_registry().capabilities
                if capability.name != "game_designer"
            ]
        }
    )
    calls = []

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=capability_registry,
        agent_runner=lambda prompt, capability, work_task: calls.append(prompt),
    )

    assert result.success is False
    assert calls == []
    assert result.work_task is not None
    assert result.work_task.status is RuntimeTaskStatus.FAILED
    assert "game_designer" in (result.work_task.last_error or "")
    assert read_project_state(project.project_id).project_id == project.project_id


def test_execute_work_task_reports_failed_director_continuation(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (
            CapabilityExecutionArtifactResult(
                artifact_markdown="# Game Design\n\nReady.",
                summary="Created a design.",
                warnings=[],
            )
        ),
        reviewer=lambda work_task, capability, context, artifact: approved_review(),
        director_runner=lambda project_id: DirectorResult(
            success=False,
            status=DirectorWorkflowStatus.FAILED,
            project_id=project_id,
            messages=[],
            error_code=DirectorErrorCode.TASK_WRITER_ERROR,
        ),
    )

    registry = read_work_task_registry(project)
    assert result.success is False
    assert result.error_code is DirectorErrorCode.TASK_WRITER_ERROR
    assert result.work_task is not None
    assert result.work_task.status is RuntimeTaskStatus.COMPLETED
    assert registry.tasks[0].status is RuntimeTaskStatus.COMPLETED
    assert any("Director continuation stopped" in msg.text for msg in result.messages)


def test_transient_capability_error_keeps_active_task_retryable(
    monkeypatch,
    tmp_path,
) -> None:  # noqa: ANN001
    project = prepare_active_work_task(monkeypatch, tmp_path)

    result = execute_work_task(
        project.project_id,
        "WT-001",
        capability_registry=load_capability_registry(),
        agent_runner=lambda prompt, capability, work_task: (_ for _ in ()).throw(
            CapabilityExecutionError("temporary provider timeout")
        ),
    )

    registry = read_work_task_registry(project)
    state = read_execution_state(project)
    assert result.success is False
    assert result.status is DirectorWorkflowStatus.WAITING_FOR_WORK
    assert result.work_task is not None
    assert result.work_task.status is RuntimeTaskStatus.IN_PROGRESS
    assert "temporary provider timeout" in (result.work_task.last_error or "")
    assert registry.tasks[0].status is RuntimeTaskStatus.IN_PROGRESS
    assert state is not None
    assert state.active_work_task_id == "WT-001"
    assert state.task_statuses["T01"] is RuntimeTaskStatus.IN_PROGRESS
