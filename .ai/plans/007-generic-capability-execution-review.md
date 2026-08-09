# Generic Capability Execution And Review

## Goal

Implement the next production milestone: execute one prepared JSON work task through its assigned analytical agent capability, persist the expected project artifact, review the result, revise up to three review attempts when needed, update runtime task state only after approval, and then invoke one Director scheduling cycle to prepare the next unblocked task.

The implementation must be generic for compatible analytical/design agent capabilities defined in the existing `src/game_studio/prompts/agents_tools_definition.json`. It must not hardcode a `game_designer`-only path.

## Context

Repository findings:

- The branch already includes the initial Director slice from `006-initial-director-orchestration.md`.
- `src/game_studio/domain/director.py` defines `ExecutionState`, `WorkTaskRegistry`, `WorkTaskRegistryEntry`, `WorkTaskSpec`, `ContextSummary`, and `DirectorResult`.
- `src/game_studio/services/director.py` prepares one work task, writes `studio/work-tasks/<WT-id>-<slug>.json`, updates `studio/work-tasks.json`, updates `studio/execution-state.json`, appends a diary entry, and stops.
- `src/game_studio/services/director_storage.py` reads and writes Director runtime artifacts and appends `studio/implementation-diary.md`.
- `src/game_studio/services/context_summarizer.py` already invokes the cheap model with structured output, but its public input is currently shaped around Director task preparation.
- `src/game_studio/services/task_writer.py` writes structured JSON work-task specs. Those JSON specs are currently displayed by the UI but not executed.
- `src/game_studio/services/llm.py` is the centralized model factory. Existing services use injectable model factories for offline tests.
- `src/game_studio/services/prompts.py` allowlists prompt files. It does not yet load arbitrary capability instruction paths from the registry.
- `src/game_studio/prompts/agents_tools_definition.json` defines analytical/design agent capabilities such as `game_designer`, `technical_architect`, `art_director`, and `level_designer`, but their `relative_path` prompt files do not currently exist in the repository.
- `src/game_studio/graph/production_planning.py` is an import-light LangGraph skeleton. Production planning execution is still owned by application services, not by a live graph runner.
- `src/game_studio/ui/project_workspace_page.py` displays Director state and work-task JSON. It does not yet provide an execute-current-work-task action.

Important artifact rule:

Runtime files already produced by the app must become part of the execution process. Do not create extra runtime files that no workflow step reads. In this task:

- `studio/work-tasks/*.json` is the immutable work-task specification consumed by the executor and displayed by the UI.
- `studio/work-tasks.json` is the mutable runtime registry consumed by the executor, Director gating, and UI.
- `studio/execution-state.json` remains the runtime source of truth for production task status.
- Expected project artifacts such as `studio/game-design.md` become inputs for later work tasks and Director readiness checks.
- `studio/implementation-diary.md` remains a human-readable log only.

## Scope

- Add a generic work-task execution application service with a public function similar to `execute_work_task(project_id, work_task_id, ...)`.
- Add deterministic prompt/context building for prepared work tasks.
- Add safe loading of required input artifacts listed by `WorkTaskSpec.required_inputs`.
- Add configurable context-size handling with a default threshold of `12000` characters.
- Reuse the existing Context Summarizer only when selected context exceeds the configured threshold.
- Add safe capability-instruction loading from registry `relative_path` values.
- Add missing prompt files only for existing registry analytical/design capabilities needed by this workflow.
- Add a generic analytical-agent execution service using LangChain structured output and the capability `model_profile`.
- Add a generic work-task reviewer service with deterministic verdict validation.
- Add a bounded revision loop with a maximum of three review attempts.
- Extend Director runtime models enough to represent completion, failed execution, and human-review-required states.
- Persist generated output only to application-controlled paths derived from `WorkTaskSpec.expected_outputs`.
- Update `work-tasks.json` and `execution-state.json` after each meaningful durable state transition.
- Invoke one Director scheduling cycle after successful task completion.
- Add Streamlit UI controls and state display for executing the active work task.
- Add focused offline tests for prompt building, execution, review, revision, runtime updates, Director continuation, and Messenger messages.
- Update documentation.

## Out Of Scope

- Parallel task execution.
- Git worktrees, commits, branches, or merge-conflict handling.
- Code workflow execution.
- QA workflow execution.
- Asset generation workflow execution.
- Generic execution of `tool` capabilities such as `git` or `messenger`.
- Generic execution of workflow capabilities such as `code_workflow`, `qa_workflow`, or `asset_generation`.
- Production Plan mutation.
- Database persistence.
- Prompt Engineer LLM step.
- Automatic acceptance after review limit failure.
- Human-review resolution UI beyond exposing the blocked state and review findings.

## Existing Code To Reuse

- `WorkTaskSpec`, `WorkTaskRegistry`, `WorkTaskRegistryEntry`, `ExecutionState`, `RuntimeTaskStatus`, and `DirectorWorkflowStatus` from `src/game_studio/domain/director.py`.
- `read_execution_state`, `write_execution_state`, `read_work_task_registry`, `write_work_task_registry`, and `append_project_diary` from `src/game_studio/services/director_storage.py`.
- `start_director_cycle`, `required_input_exists`, and existing safe artifact-name rules from `src/game_studio/services/director.py` where behavior overlaps.
- `read_project_document`, `write_project_document`, `project_document_exists`, `read_project_state`, `write_project_state`, `read_production_plan_json`, and `append_project_log` from `src/game_studio/services/project_storage.py`.
- `load_capability_registry` and `CapabilityRegistry` contracts.
- `get_model` and `ModelProfile` model-selection patterns from `src/game_studio/services/llm.py`.
- Existing structured-output service patterns in `project_brief_creator`, `production_planner`, `project_plan_reviewer`, `context_summarizer`, and `task_writer`.
- Existing `messenger` deterministic message helpers.
- Existing UI session model selection helpers.

No existing service executes prepared work-task JSON or reviews generated work-task artifacts, so add focused services rather than extending production planning.

## Proposed Changes

1. Extend runtime configuration

   Likely file:

   - `src/game_studio/config/project.py`

   Add:

   - `WORK_TASK_CONTEXT_SUMMARY_THRESHOLD_CHARS = 12000`
   - `MAX_WORK_TASK_REVIEW_ATTEMPTS = 3`

   These constants must be used by the execution service and tests. Do not place the threshold in UI code or hardcode it in prompt building.

2. Extend Director runtime contracts

   Likely file:

   - `src/game_studio/domain/director.py`

   Add:

   - `RuntimeTaskStatus.WAITING_FOR_HUMAN_REVIEW`
   - optionally `DirectorWorkflowStatus.WAITING_FOR_HUMAN_REVIEW`
   - `WorkTaskReviewSeverity`: `critical`, `major`, `medium`, `minor`
   - `WorkTaskReviewVerdict`: `approved`, `changes_requested`
   - `WorkTaskReviewFinding`
   - `WorkTaskReviewResult`
   - `CapabilityExecutionArtifactResult`
   - `WorkTaskExecutionStatus` or reuse `DirectorWorkflowStatus` carefully for service results
   - `WorkTaskExecutionResult`

   Extend `WorkTaskRegistryEntry` with small, actively used runtime metadata:

   - `review_attempts: int`
   - `output_files: list[str]`
   - `last_review: WorkTaskReviewResult | None`
   - `last_error: str | None`

   Keep `WorkTaskSpec` immutable in practice. Do not update `studio/work-tasks/<WT>.json` during execution; that file is the input spec.

3. Add capability prompt loading

   Likely files:

   - `src/game_studio/services/prompts.py`
   - `src/game_studio/prompts/design/game_designer.md`
   - `src/game_studio/prompts/design/level_designer.md`
   - `src/game_studio/prompts/technical/technical_architect.md`
   - `src/game_studio/prompts/art/art_director.md`
   - `src/game_studio/prompts/work_task_reviewer.md`

   Add a safe helper such as:

   - `load_capability_prompt(relative_path: str) -> str`

   It must resolve paths under `PROMPT_ROOT`, reject traversal, and only load files that exist. Use this for registry `relative_path` values instead of adding ad hoc filesystem reads.

   Add prompt files only for existing registry capabilities. Do not add new capability entries to `agents_tools_definition.json` unless a later task explicitly requires it.

4. Add work-task storage helpers

   Likely file:

   - `src/game_studio/services/director_storage.py`

   Add helpers:

   - `find_work_task_entry(registry, work_task_id) -> WorkTaskRegistryEntry | None`
   - `read_work_task_spec(project, entry) -> WorkTaskSpec`
   - `update_work_task_entry(registry, updated_entry) -> WorkTaskRegistry`

   These keep the generated work-task JSON in process:

   - Director creates it.
   - Executor reads it.
   - UI displays it.

5. Add deterministic prompt/context builder

   Likely file:

   - `src/game_studio/services/work_task_prompt_builder.py`

   Responsibilities:

   - Resolve and load exactly `WorkTaskSpec.required_inputs`.
   - Preserve each artifact filename in a structured context object.
   - Reject missing input before any target agent call.
   - Reject unsafe filenames, path separators, `.` and `..`.
   - Measure selected artifact context size.
   - Use original context when size is at or below `WORK_TASK_CONTEXT_SUMMARY_THRESHOLD_CHARS`.
   - Call the existing context summarizer only when size exceeds the threshold.
   - Emit or return message texts describing loaded filenames and context-size behavior.
   - Compose the final target-agent request deterministically from:
     - capability instructions,
     - work-task JSON,
     - original or summarized project context,
     - optional previous generated result and review findings during revision.

   Do not create any prompt-building LLM step.

   If the current `context_summarizer` input shape is too tied to Director task preparation, refactor it minimally so it can summarize a selected context plus explicit required artifact names. Avoid adding a second summarizer service.

6. Add generic analytical-agent executor

   Likely file:

   - `src/game_studio/services/capability_execution.py`

   Public function:

   - `run_capability_agent(...) -> CapabilityExecutionArtifactResult`

   Behavior:

   - Accept the prompt built by the deterministic prompt builder.
   - Use `get_model(capability.model_profile or ModelProfile.STANDARD, model_selection)`.
   - Use structured output with a generic schema such as:
     - `artifact_markdown`
     - `summary`
     - `warnings`
   - Translate provider and validation errors into a controlled service exception.
   - Use injectable model factories for tests.

   Generic support rule:

   - This executor supports agent capabilities with safe prompt instructions and Markdown document outputs.
   - It must reject `CapabilityType.TOOL`.
   - It must reject workflow capabilities for this milestone.
   - It must reject tasks whose expected outputs cannot be safely persisted as project-relative Markdown artifacts.

   Do not trust output filenames from the LLM. The generated Markdown content is written to application-controlled paths derived from `WorkTaskSpec.expected_outputs`.

7. Add artifact persistence renderer

   Likely file:

   - `src/game_studio/services/work_task_outputs.py`

   Responsibilities:

   - Convert `WorkTaskSpec.expected_outputs` to safe project-relative paths, currently `studio/<filename>`.
   - For this milestone, support one expected Markdown output per analytical work task unless tests and validation cover multiple outputs.
   - Persist the generated artifact using `write_project_document`.
   - Return the list of output filenames for registry metadata and Messenger messages.

   Do not let the LLM choose output locations.

8. Add generic work-task reviewer

   Likely file:

   - `src/game_studio/services/work_task_reviewer.py`
   - `src/game_studio/prompts/work_task_reviewer.md`

   Public function:

   - `run_work_task_reviewer(...) -> WorkTaskReviewResult`

   Inputs:

   - work task,
   - assigned capability,
   - relevant input context,
   - generated artifact,
   - acceptance criteria.

   Deterministic validation:

   - `critical`, `major`, or `medium` findings require `changes_requested`.
   - no findings require `approved`.
   - minor-only findings may approve.
   - reject or normalize inconsistent LLM verdicts deterministically; prefer rejection if normalization would hide ambiguity.

   Use injectable fake models in tests. Do not add live LLM tests.

9. Add work-task execution application service

   Likely file:

   - `src/game_studio/services/work_task_execution.py`

   Public function:

   - `execute_work_task(project_id, work_task_id, *, model_selection=None, capability_registry=None, agent_runner=None, reviewer=None, summarizer=None) -> WorkTaskExecutionResult`

   Process:

   1. Load project.
   2. Load `execution-state.json`.
   3. Load `work-tasks.json`.
   4. Find the work-task registry entry.
   5. Load immutable work-task JSON from `entry.task_file`.
   6. Resolve `assigned_capability`.
   7. Reject unknown, tool, workflow, or unsupported output capability before LLM calls.
   8. Mark work task `in_progress` and persist registry.
   9. Append diary entry: `- Started WT-001 using <capability>.`
   10. Load required input artifacts through the prompt builder.
   11. Build and execute the first agent prompt.
   12. Persist the generated expected artifact.
   13. Run generic review.
   14. If approved, complete the work task and source production task.
   15. If changes requested and attempts remain, build revision prompt using the previous result and review findings, then repeat execution/review.
   16. If the third review still requests changes, mark the work task and source production task `waiting_for_human_review`, persist final review metadata, append diary, emit Messenger warning, and stop.
   17. On success, clear `active_work_task_id`, update runtime state, append diary, emit Messenger success, then invoke `start_director_cycle(project_id, ...)` once to prepare the next unblocked work task.

   Persistence order for successful completion:

   1. generated expected output artifact,
   2. work-task registry update,
   3. execution-state update,
   4. diary entry,
   5. project messages update,
   6. Director continuation.

   Persistence order for human-review-required:

   1. latest generated output artifact,
   2. work-task registry update with review result and attempt count,
   3. execution-state update to waiting-for-human-review,
   4. diary entry,
   5. project messages update.

   No extra per-attempt files should be created. Review data that must survive should be stored in `work-tasks.json` metadata and displayed by the UI.

10. Add UI execution control

    Likely file:

    - `src/game_studio/ui/project_workspace_page.py`

    Add:

    - an `Execute Work Task` button when exactly one active work task exists and its status is `ready` or `in_progress`;
    - disabled state when Director/runtime state cannot be read, no active work task exists, or the active work task is waiting for human review/completed/failed;
    - a Streamlit spinner around `execute_work_task`;
    - display of meaningful returned Messenger messages;
    - display of work-task review attempt count, last review verdict/findings, output filenames, and waiting-for-human-review state.

    Keep execution rules in services. UI should only render state and invoke the service.

11. Documentation

    Likely file:

    - `README.md`

    Document:

    - prepared work-task JSON is consumed by the executor;
    - `work-tasks.json` tracks mutable work-task runtime metadata;
    - expected output artifacts under `studio/` are generated only by application-controlled paths and become later task inputs;
    - review attempts are bounded to three;
    - approved Production Plan remains immutable;
    - Director continuation prepares the next work task but does not run it automatically.

## Data Contracts

Extend or add Pydantic models in `domain/director.py` unless a new module is clearly cleaner.

`CapabilityExecutionArtifactResult`:

- `artifact_markdown: str`
- `summary: str`
- `warnings: list[str]`

`WorkTaskReviewFinding`:

- `severity: WorkTaskReviewSeverity`
- `message: str`
- optional `suggested_correction: str | None`

`WorkTaskReviewResult`:

- `verdict: WorkTaskReviewVerdict`
- `summary: str`
- `findings: list[WorkTaskReviewFinding]`
- `requested_corrections: list[str]`

`WorkTaskExecutionResult`:

- `success: bool`
- `project_id`
- optional `project`
- optional `execution_state`
- optional `work_task`
- `messages`
- `status`
- optional `error_code`
- optional Director continuation result/messages

`WorkTaskRegistryEntry` additions:

- `review_attempts`
- `output_files`
- `last_review`
- `last_error`

Use the existing `WorkTaskSpec` JSON as the immutable task input; do not fold generated results back into it.

## Error Handling

- Missing project, missing execution state, missing registry, missing work-task entry, unreadable work-task JSON, or invalid work-task JSON returns a controlled error and Messenger message.
- Missing required input artifact stops before the agent call and emits a clear message listing the missing filename.
- Unsupported capability type stops before the agent call.
- Missing capability prompt stops before the agent call.
- Context summarization failure stops execution and does not fall back to incomplete context.
- Agent provider or structured-output validation failure stops execution, logs `logs/work-task-execution.log`, and does not mark the source production task completed.
- Reviewer provider or validation failure stops execution and does not mark the source production task completed.
- Failed review after the third attempt sets waiting-for-human-review state and does not invoke Director continuation.
- Production Plan must remain byte-for-byte unchanged throughout execution and review.

## Tests

Add offline tests only.

Likely files:

- `tests/test_work_task_prompt_builder.py`
- `tests/test_capability_execution_service.py`
- `tests/test_work_task_reviewer_service.py`
- `tests/test_work_task_execution.py`
- updates to `tests/test_director_service.py`
- updates to `tests/test_project_workspace_page.py`
- updates to `tests/project_fixtures.py`

Required coverage:

- Prompt builder loads exact `required_inputs`.
- Prompt builder fails before model calls when an input is missing.
- Prompt builder preserves filenames and omits internal filesystem paths.
- Context below threshold uses original context and does not call summarizer.
- Context above threshold calls the existing context summarizer.
- Capability prompt loading rejects traversal and missing prompts.
- Capability resolution accepts existing analytical/design agent capabilities.
- Capability resolution rejects unknown capability.
- Capability resolution rejects `git` and `messenger`.
- Capability resolution rejects workflow capabilities in this analytical-agent executor.
- Executor uses capability `model_profile`.
- Successful structured agent result is persisted to the expected output path.
- Invalid agent output fails safely.
- Expected output path comes from `WorkTaskSpec.expected_outputs`, not from the LLM.
- Review with no findings is approved.
- Review with minor-only findings may approve.
- Review with medium, major, or critical findings requires changes.
- First-pass approval completes the work task and source production task.
- Review failure triggers revision.
- Revised result may pass and complete.
- Third failed review sets waiting-for-human-review state.
- Completion updates `work-tasks.json`, `execution-state.json`, project messages, and diary.
- Production Plan remains byte-for-byte unchanged.
- Director continuation sees a newly unblocked task and prepares only one next work task.
- Messenger messages cover loaded files, context-size behavior, capability start, artifact creation, review start/result, revision attempt, completion, human-review-required, and Director continuation.
- UI execution button is enabled only for an active executable work task.

## Validation Commands

Run:

```powershell
.venv\Scripts\python.exe -m pytest --basetemp .pytest-tmp
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
```

The workspace-local pytest base temp is used because this environment has previously denied access to the default Windows pytest temp root.

## Acceptance Criteria

- A prepared work task such as `WT-001` is loaded from `studio/work-tasks/*.json`.
- The assigned capability is resolved from `agents_tools_definition.json`.
- Tool and workflow capabilities are rejected by the analytical-agent executor.
- Capability instructions are loaded safely from registry `relative_path`.
- Required input artifacts are loaded exactly from `WorkTaskSpec.required_inputs`.
- Context is summarized only when it exceeds the configured threshold.
- The selected capability is invoked through the centralized LLM service using its configured model profile.
- The generated artifact is persisted only to the expected application-controlled output path.
- A generic reviewer validates the generated artifact against the work task.
- Revisions are bounded to three review attempts.
- Work task and source production task are completed only after reviewer approval.
- Failed third review leaves the workflow waiting for human review and does not continue.
- Successful completion clears the active work task and invokes one Director scheduling cycle.
- Newly unblocked tasks are discovered through immutable Production Plan dependencies plus runtime state.
- `production-plan.json` remains unchanged.
- Every runtime file generated or updated by this task is read by a later step, displayed by UI, or used as future task input.
- Tests and lint/format checks pass.

## Risks And Notes

- The registry currently references analytical/design prompt files that do not exist. Add prompt files for existing registry capabilities rather than creating new capability names.
- There are no capability-specific output schemas yet. Use a generic structured Markdown artifact schema for this milestone and keep renderer/persistence deterministic.
- Avoid per-attempt output or review files. They are tempting for debugging but would create runtime files not needed by the current process. Keep latest artifact output, registry metadata, execution state, diary, and project messages as the durable records.
- If future tasks need human review resolution, they can consume the waiting-for-human-review registry metadata added here.
- Do not mutate `WorkTaskSpec` JSON after creation. It is the durable task input, not mutable execution state.
