# Initial Director Orchestration

## Goal

Implement the first Director production cycle as deterministic Python orchestration. Pressing `Start Production` on an approved project should initialize or load runtime production state, select exactly one executable production task from the approved `studio/production-plan.json`, prepare a work-task document for the correct execution capability, persist runtime artifacts, notify the user through Messenger, and stop without executing the assigned capability.

## Context

The repository already has the production-planning slice implemented:

- `src/game_studio/domain/production_plan.py` defines the immutable high-level `ProductionPlanDocument`, production tasks, milestones, approval status and workflow result models.
- `src/game_studio/services/production_planning_workflow.py` creates, reviews, approves and commits `studio/production-plan.json`. Approval moves the project to `ProjectStage.PRODUCTION_PLAN_APPROVED`; commit failure restores the previous draft state.
- `src/game_studio/services/project_storage.py` provides safe project-relative document reads/writes and project log appends.
- `src/game_studio/services/capability_registry.py` loads `src/game_studio/prompts/agents_tools_definition.json` into the typed capability registry.
- `src/game_studio/services/messenger.py` is the reusable deterministic message system.
- `src/game_studio/ui/project_workspace_page.py` already shows the `Start Production` button after plan approval, but it currently displays a placeholder.
- Existing LLM services use injectable model factories and structured outputs so tests can run without live provider calls.

The approved production plan must remain immutable after human approval. Runtime task status belongs in a separate Director execution-state artifact.

Assumption: `ProjectStage.PRODUCTION_PLAN_APPROVED` plus an approved `ProductionPlanDocument` is the current persisted signal that the production-plan commit succeeded, because `approve_production_plan` rolls back if the commit fails.

## Scope

- Add runtime Director domain contracts for execution state, work-task registry entries, work-task documents, selected context, summarizer output, task-writer output and Director results.
- Add deterministic Director service functions for one scheduling cycle.
- Add project storage helpers for:
  - `studio/execution-state.json`
  - `studio/work-tasks.json`
  - `studio/work-tasks/<work-task-id>-<slug>.md`
  - `studio/implementation-diary.md`
- Add capability resolution that selects only `agent` or `workflow` capabilities as work-task owners and treats tools such as `git` and `messenger` as supporting capabilities.
- Add deterministic executable-task detection using only `tasks[].blocked_by` for execution dependencies.
- Add context collection from required inputs, the selected production task, capability definition and approved Project Brief.
- Add a cheap-model context summarizer with structured output.
- Add a dedicated `task_writer` prompt and structured task-writer service.
- Wire the project page `Start Production` button to the Director service.
- Display current Director progress, Messenger messages, selected production task, generated work task, assigned capability and runtime task state.
- Add tests covering runtime initialization, scheduling, capability resolution, context selection, LLM-service boundaries, persistence and UI-callable behavior.
- Update documentation for Director responsibilities and runtime artifacts.

## Out of scope

- Executing Game Designer, Technical Architect, Art Director, Task Planner, Code Workflow, QA Workflow or any other downstream capability.
- Creating a Director LLM prompt or Director agent.
- Parallel task execution.
- Git branching strategy for production tasks.
- Automatic task completion.
- Automatic repeated Director continuation.
- Document versioning or stale-work-task regeneration.
- Redesigning production-plan schema, approval flow, Project Brief lifecycle, Settings, Git helpers or LLM model selection.

## Existing code to reuse

- `ProductionPlanDocument`, `ProductionTask`, `ProductionTaskStatus` from `src/game_studio/domain/production_plan.py` for the immutable approved plan input.
- `ProjectState`, `ProjectStage`, `UserMessage`, `utc_now` from `src/game_studio/domain/project.py`.
- `CapabilityRegistry`, `CapabilityDefinition`, `CapabilityType` from `src/game_studio/domain/capabilities.py`.
- `load_capability_registry` from `src/game_studio/services/capability_registry.py`.
- `read_project_state`, `write_project_state`, `read_brief_markdown`, `read_production_plan_json`, `read_project_document`, `write_project_document`, `append_project_log` from `src/game_studio/services/project_storage.py`.
- `messenger.progress`, `messenger.success`, `messenger.warning`, `messenger.error` from `src/game_studio/services/messenger.py`.
- `get_model` and `ModelProfile` patterns from existing LLM services.
- `load_prompt` allowlist pattern in `src/game_studio/services/prompts.py`.
- Existing fake structured model patterns in tests such as `tests/test_production_planner_service.py`.

No suitable existing abstraction owns Director runtime state or work-task registry persistence, so add small focused models and helpers rather than extending `ProductionPlanDocument`.

## Proposed Changes

1. Add Director domain contracts

   Likely files:

   - `src/game_studio/domain/director.py`

   Define the minimum runtime models:

   - `RuntimeTaskStatus`: `pending`, `ready`, `in_progress`, `completed`, `failed`.
   - `DirectorWorkflowStatus`: `idle`, `waiting_for_work`, `blocked`, `failed`, `completed`, `paused`.
   - `DirectorErrorCode`: `precondition_failed`, `not_found`, `capability_error`, `no_executable_task`, `context_error`, `summarizer_error`, `task_writer_error`, `storage_error`.
   - `ExecutionState`: project ID, plan document version, task status mapping, selected task ID, active work task ID, paused flag, workflow status, timestamps.
   - `WorkTaskRegistry` and `WorkTaskRegistryEntry`: lightweight metadata only.
   - `ContextArtifact`, `SelectedTaskContext`, `ContextSummary`, `WorkTaskSpec`, `DirectorResult`.

   Keep detailed task instructions out of the registry and inside Markdown work-task files.

2. Add Director storage helpers

   Likely files:

   - `src/game_studio/services/director_storage.py` or focused additions to `project_storage.py`

   Implement read/write helpers using existing project-relative storage:

   - `read_execution_state(project) -> ExecutionState | None`
   - `write_execution_state(project, state) -> None`
   - `read_work_task_registry(project) -> WorkTaskRegistry`
   - `write_work_task_registry(project, registry) -> None`
   - `write_work_task_document(project, entry, markdown) -> None`
   - `append_project_diary(project, text) -> None`

   Use `write_project_document` for atomic writes. Treat missing execution state and missing work-task registry as empty first-run state, not as errors.

3. Add deterministic scheduling helpers

   Likely files:

   - `src/game_studio/services/director.py`

   Implement pure helpers that are easy to unit test:

   - `initialize_execution_state(project, document)`.
   - `find_executable_tasks(document, execution_state, registry, project, capability_registry)`.
   - `is_task_executable(task, context)`.
   - `select_next_task(tasks)` using production-plan order, then task ID order as fallback.
   - `resolve_execution_capability(task, registry)`.

   Execution dependency rules must use only `ProductionTask.blocked_by`. Milestone dependencies are informational and must not be read by scheduling.

   Capability resolution must consider `CapabilityType.AGENT` and `CapabilityType.WORKFLOW` execution targets. `CapabilityType.TOOL` entries are supporting capabilities and must never become `assigned_capability`.

4. Add runtime validation for executable tasks

   Keep this narrower than production-plan structural validation. Check only runtime conditions:

   - project is not paused,
   - task is not completed or in progress,
   - no active work task already exists for that production task,
   - each `blocked_by` task is completed in `execution-state.json`,
   - each required input resolves to an existing artifact,
   - at least one valid execution capability exists.

   Required input resolution should support known initial artifacts explicitly:

   - `project-brief.md` -> `project.project_brief.path`
   - `production-plan.json` -> `project.document_paths.production_plan`

   For later generated artifacts, accept the artifact only when the producing production task is completed in runtime state and the corresponding file exists under the project workspace. Keep this deterministic and project-relative.

5. Add deterministic context selection

   Likely files:

   - `src/game_studio/services/director.py`

   Build `SelectedTaskContext` from:

   - selected production task,
   - selected execution capability definition,
   - approved Project Brief Markdown,
   - required input artifact contents.

   Do not load the entire project workspace. Do not include unrelated documents.

6. Add Context Summarizer service

   Likely files:

   - `src/game_studio/services/context_summarizer.py`
   - `src/game_studio/prompts/context_summarizer.md`
   - `src/game_studio/services/prompts.py`

   Use `ModelProfile.CHEAP` and structured output. The summary model should only reduce selected context and must preserve requirements, constraints, acceptance criteria and referenced artifact names. The service should follow the existing injectable `model_factory` pattern and translate provider or validation errors into a domain-specific exception.

7. Add Task Writer service

   Likely files:

   - `src/game_studio/services/task_writer.py`
   - `src/game_studio/prompts/task_writer.md`
   - `src/game_studio/services/prompts.py`

   Inputs:

   - selected production task,
   - summarized context,
   - execution capability definition,
   - expected outputs,
   - acceptance criteria.

   Output:

   - one structured `WorkTaskSpec` rendered to `studio/work-tasks/<id>-<slug>.md`.

   The task writer must not schedule tasks, alter dependencies, expand project scope or execute the capability. Use `ModelProfile.STANDARD` unless the selected execution capability has a more specific `model_profile`; in either case make the choice explicit in tests.

8. Add the one-cycle Director application service

   Likely files:

   - `src/game_studio/services/director.py`

   Public function:

   - `start_director_cycle(project_id, *, model_selection=None, capability_registry=None, summarizer=None, task_writer=None) -> DirectorResult`

   Cycle order:

   - load project,
   - validate project stage and approved plan,
   - load immutable `ProductionPlanDocument`,
   - initialize or load `ExecutionState`,
   - load `WorkTaskRegistry`,
   - emit Messenger progress messages,
   - find executable tasks,
   - select exactly one,
   - collect selected context,
   - call context summarizer,
   - call task writer,
   - persist work-task Markdown,
   - persist registry,
   - update execution state,
   - append project diary entry,
   - append the new messages to `ProjectState.messages`,
   - persist project state,
   - return success and stop.

   Persistence order must be:

   1. work-task document,
   2. work-task registry,
   3. execution state,
   4. diary,
   5. project messages / Messenger success.

   If no task is executable because work is already active, return a visible warning result rather than creating a duplicate work task.

9. Add project-page integration

   Likely files:

   - `src/game_studio/ui/project_workspace_page.py`

   Replace the placeholder under `Start Production` with a call to `start_director_cycle(project.project_id, model_selection=get_model_selection_state())`. Render returned messages immediately, refresh project navigation cache on success, and rerun to show persisted Director state.

   Add a compact Director section that reads persisted execution state and work-task registry and shows:

   - Director workflow status,
   - selected production task,
   - active work task,
   - assigned capability,
   - runtime task state,
   - link/path to generated work-task file.

   Keep Streamlit as a rendering and invocation layer only. Scheduling logic must remain in services.

10. Update documentation

    Likely files:

    - `README.md` or an existing architecture document if one is present.

    Document:

    - Director is deterministic orchestration, not an LLM agent,
    - `production-plan.json` is immutable after approval,
    - `execution-state.json` is runtime source of truth,
    - `work-tasks.json` is a lightweight registry,
    - task dependencies use `tasks[].blocked_by`; milestone dependencies are reporting-only,
    - one invocation prepares one work task and stops.

## Data Contracts

`ExecutionState` should be serializable JSON and independent of Streamlit and LangChain:

- `document_type`: `"execution_state"`
- `version`: integer
- `project_id`: string
- `production_plan_version`: integer
- `workflow_status`: `DirectorWorkflowStatus`
- `task_statuses`: mapping from production task ID to `RuntimeTaskStatus`
- `selected_task_id`: optional string
- `active_work_task_id`: optional string
- `paused`: bool
- `created_at`, `updated_at`: datetimes

`WorkTaskRegistry`:

- `document_type`: `"work_task_registry"`
- `version`: integer
- `tasks`: list of `WorkTaskRegistryEntry`

`WorkTaskRegistryEntry`:

- `id`: `WT-001` style identifier
- `source_task_id`: production task ID
- `assigned_capability`: capability name
- `status`: `RuntimeTaskStatus` or a dedicated work-task status with the same values
- `task_file`: project-relative path such as `studio/work-tasks/WT-001-define-core-gameplay.md`
- `created_at`, `updated_at`: datetimes

`ContextSummary`:

- concise summary text,
- preserved requirements,
- preserved constraints,
- referenced artifacts,
- warnings or omissions if any.

`WorkTaskSpec`:

- title,
- source task ID,
- assigned capability,
- summary,
- instructions,
- required inputs,
- expected outputs,
- acceptance criteria.

`DirectorResult`:

- `success`,
- `status`,
- `project_id`,
- optional `project`,
- optional `execution_state`,
- optional `work_task`,
- `messages`,
- optional `error_code`.

## Error Handling

- Missing project, unreadable documents or storage failures return `DirectorResult(success=False, error_code=storage_error or not_found)` and a Messenger error.
- Project Brief not approved, Production Plan not approved or wrong project stage returns `precondition_failed`.
- Invalid or missing capability registry returns `capability_error`.
- A task with only tool capabilities is not executable and should produce a visible warning if no other task can run.
- Missing required input prevents that task from being executable and should be included in diagnostic details.
- Existing active work task prevents duplicate work-task creation.
- Summarizer and task-writer provider or validation failures return controlled errors and append a project log line to `logs/director.log`.
- Do not mutate `studio/production-plan.json` on any Director success or failure path.

## Tests

Add unit tests without live LLM calls.

Likely files:

- `tests/test_director_models.py`
- `tests/test_director_service.py`
- `tests/test_context_summarizer_service.py`
- `tests/test_task_writer_service.py`
- updates to `tests/project_fixtures.py`
- optional focused UI helper tests if existing Streamlit tests can exercise the new state display without running Streamlit

Required coverage:

- first Director run creates execution state from an approved production plan.
- runtime state becomes source of truth and `production-plan.json` content is unchanged.
- dependency-completed task is executable.
- dependency-missing task is not executable.
- required input missing makes a task not executable.
- unknown or tool-only execution capability makes a task not executable.
- existing active work task prevents duplicate work-task creation.
- exactly one task is selected per invocation.
- selection follows production-plan task order.
- `tasks[].blocked_by` is used for scheduling and milestone dependencies are ignored.
- capability resolution picks `agent`/`workflow` and does not assign `git` or `messenger`.
- context selection loads only required artifacts and approved Project Brief.
- context summarizer uses `ModelProfile.CHEAP` and accepts structured fake output.
- task writer receives selected task, summary, capability, expected outputs and acceptance criteria.
- generated work task preserves acceptance criteria.
- work-task Markdown, work-task registry, execution state and diary entry are persisted on success.
- project messages include deterministic Messenger progress and success messages.
- Director stops after preparing one work task and does not call any downstream capability.
- failure paths write useful entries to `logs/director.log`.

Reuse the existing fake structured model pattern from production-planner tests. Do not add live model tests to the default suite.

## Validation Commands

Run:

```powershell
python -m pytest
```

If the repository has configured lint or format commands available in the environment, also run the existing lint command used by the project. Do not add new tooling for this task.

## Acceptance Criteria

- `Start Production` is available only for projects with an approved Project Brief and approved Production Plan.
- Pressing `Start Production` initializes or loads `studio/execution-state.json`.
- The Director reads `studio/production-plan.json` but never mutates it.
- Runtime task statuses are stored only in `studio/execution-state.json`.
- The Director finds executable tasks using only `tasks[].blocked_by` task dependencies.
- Milestone dependencies are not used for scheduling.
- The Director selects exactly one executable task deterministically.
- The selected work-task owner is an `agent` or `workflow` capability, never a `tool`.
- `studio/work-tasks.json` is created or updated with lightweight metadata.
- One detailed work-task Markdown file is created under `studio/work-tasks/`.
- A concise production diary entry is appended after successful persistence.
- Messenger messages make the result visible in the project page.
- A second invocation while an active work task exists does not create a duplicate.
- No downstream production capability is executed.
- Relevant tests pass without live LLM APIs.

## Risks and Notes

- The current production-plan approval flow does not store a separate commit-success flag. Treating `ProjectStage.PRODUCTION_PLAN_APPROVED` as commit success is reasonable because approval rollback already handles commit failure.
- Required-input resolution for future generated artifacts should stay conservative. Accept generated artifacts only when the producing runtime task is completed and the file exists project-relative.
- `task_writer` and `context_summarizer` are internal services for this workflow, not new production capabilities in `agents_tools_definition.json` unless a later task explicitly requires exposing them.
- Keep Director orchestration in services rather than UI or LangGraph for this milestone. A later LangGraph Director can reuse these deterministic helpers if needed.
