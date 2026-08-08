# Add Production Planning Workflow

## Goal

Implement the first LangGraph-backed production-planning workflow for an approved Project Brief. Pressing `Send to Director` should create a reviewed draft `studio/production-plan.json`, pause for human approval, then commit the approved production plan without starting actual game production.

## Context

Repository finding:
- Current project creation, storage, Project Brief generation, Project Brief approval, project navigation, settings, and Git initialization are implemented through `src/game_studio/services/project_workflow.py`, `src/game_studio/services/project_storage.py`, `src/game_studio/services/git.py`, and Streamlit pages under `src/game_studio/ui/`.
- `ProjectState` in `src/game_studio/domain/project.py` currently tracks project metadata, `ProjectBriefDocumentState`, `ProjectStage`, `ProjectWorkflowResult`, and user-facing `UserMessage` values.
- User-facing messages already exist as `UserMessage`, `MessageSource`, and `MessageType`, but message creation is duplicated in `project_workflow.py` and `project_brief_creator.py`.
- `Send to Director` is currently only a placeholder on `src/game_studio/ui/project_workspace_page.py` once the Project Brief is approved.
- `src/game_studio/prompts/agents_tools_definition.json` exists and lists available capabilities. The planning capability is named `project_planner`; do not invent a separate unavailable `production_planner` capability.
- `src/game_studio/prompts/production_planner.md` exists and instructs a planner to return JSON only, using available capability names.
- The capability registry includes `project_plan_reviewer`, but no matching reviewer prompt file is present in the repository.
- There is no `src/game_studio/graph/` package yet and no `langgraph` dependency in `pyproject.toml`.
- `README.md` documents the current placeholder `Send to Director` behavior and should be updated when the workflow becomes real.

Implementation diary finding:
- The diary records the initial project setup, Gemini settings, Project Brief workflow, persistent workspace settings, project Git repositories, and Project Brief approval lifecycle.

External documentation finding:
- LangGraph human approval should use an interrupt/resume flow with a checkpointer and stable `thread_id`; the interrupt payload must be JSON-serializable and side effects before an interrupt must be idempotent. See the official LangGraph interrupt and persistence docs: https://docs.langchain.com/oss/python/langgraph/interrupts and https://docs.langchain.com/oss/python/langgraph/persistence.
- For this local single-user MVP, the official SQLite checkpointer package is a reasonable durable checkpointer option. `langgraph-checkpoint-sqlite` provides `SqliteSaver`: https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver.

Assumption:
- The user-created `production_planner.md` is the prompt for the existing registry capability named `project_planner`. The implementation should align loader/registry metadata rather than creating a second planner agent.
- The workflow may persist graph checkpoints under the project `studio/` directory, for example `studio/langgraph-checkpoints.sqlite`, because the project workspace is already persistent local storage.

Depends on:
- `.ai/plans/004-persistent-project-workspace-approval.md` and the current implemented Project Brief approval behavior.

## Scope

- Add the minimal LangGraph dependency and first explicit production-planning graph.
- Add production-plan and plan-review domain contracts.
- Load and validate `agents_tools_definition.json` as the capability registry.
- Use the existing `project_planner` capability with the existing `production_planner.md` prompt.
- Add the missing minimal prompt for the existing `project_plan_reviewer` capability only if no prompt is present.
- Add fakeable LLM services for production planning and project-plan review with structured output.
- Add deterministic precondition validation before any planning/review LLM call.
- Add a bounded planner/reviewer revision loop.
- Persist reviewed draft plans as `studio/production-plan.json`.
- Pause for human approval and resume through LangGraph interrupt/checkpointing.
- Commit the approved plan only after human approval.
- Add deterministic user-facing progress, success, warning, error, and approval-required messages using the existing `UserMessage` model.
- Update Streamlit project workspace UI for planning, approval, and disabled/enabled `Start Production`.
- Add tests for preconditions, graph routing, planner/reviewer services, messages, Git safety, persistence, and UI/session behavior.
- Update README documentation for the new milestone.

## Out of scope

- Actual Director agent implementation.
- Actual production execution after the plan is approved.
- Running Game Designer, Technical Architect, Art Director, Level Designer, Task Planner, Code Workflow, QA Workflow, or QA Reviewer.
- Creating prompts or services for later registry capabilities that are not executed in this milestone.
- Feature branches, worktrees, automatic stash/reset/checkout, or conflict resolution.
- Database-backed application storage beyond the local LangGraph checkpoint file.
- Live LLM calls in default tests.
- Redesigning Project Brief lifecycle, Settings architecture, Git initialization, or project creation.

## Existing code to reuse

- Extend `src/game_studio/domain/project.py` for project lifecycle metadata and message enum values.
- Reuse `ProjectState`, `ProjectWorkflowResult`, `UserMessage`, `MessageType`, and the existing messages list instead of adding a separate message store.
- Reuse and lightly extend `src/game_studio/services/project_storage.py` for safe project path resolution and document reads/writes.
- Reuse `src/game_studio/services/prompts.py` allowlisted prompt loading; extend it for the new prompt and registry JSON loading.
- Reuse `src/game_studio/services/llm.py` and `ModelProfile` for fakeable model creation.
- Reuse `src/game_studio/services/git.py` as the only boundary for Git subprocess calls; extend it with status/branch/clean checks.
- Reuse `src/game_studio/services/project_workflow.py` patterns for service results, persisted project updates, registry refresh, and fakeable callables.
- Reuse Streamlit session helpers in `src/game_studio/ui/session.py` for UI-only working state, while persisted plan/checkpoint state remains project-local.

No existing LangGraph graph, capability registry loader, production-plan model, plan-review model, or reusable Messenger helper was found.

## Proposed changes

1. Add dependencies for the first graph.
   - Intended behavior:
     - The project can build a synchronous LangGraph `StateGraph` and persist checkpoints locally.
   - Likely affected files:
     - `pyproject.toml`
   - Important flow:
     - Add `langgraph>=1.2,<2`.
     - Add `langgraph-checkpoint-sqlite>=3.1,<4` for a local SQLite checkpointer.
   - Constraints:
     - Do not add a separate web service, database server, or async graph stack for this milestone.

2. Add reusable Messenger/message helper.
   - Intended behavior:
     - Workflows create consistent `UserMessage` values through one deterministic helper.
   - Likely affected files:
     - `src/game_studio/domain/project.py`
     - `src/game_studio/services/messenger.py`
     - `src/game_studio/services/project_workflow.py`
     - tests for existing workflow messages
   - Important flow:
     - Add `MessageType.APPROVAL_REQUIRED` and `MessageType.PROGRESS` only if the UI/tests need distinct rendering; otherwise keep existing enum values and use text plus `INFO`/`SUCCESS`/`WARNING`/`ERROR`.
     - Add `MessageSource.PROJECT_PLANNER`, `MessageSource.PROJECT_PLAN_REVIEWER`, and optionally `MessageSource.MESSENGER` only for real message sources used by this workflow.
     - Implement small functions such as `info(text)`, `success(text)`, `warning(text)`, `error(text)`, `approval_required(text)`, and `progress(text)` returning `UserMessage`.
     - Refactor existing `_message(...)` usages in `project_workflow.py` to call the shared helper without changing existing behavior.
   - Constraints:
     - Messenger is not an LLM agent.
     - Do not create another persisted message table or chat transcript.
     - Continue storing project-visible messages in `ProjectState.messages`.

3. Add capability registry loading and validation.
   - Intended behavior:
     - The workflow reads `agents_tools_definition.json`, validates it, and gives the planner/reviewer only available capability names.
   - Likely affected files:
     - `src/game_studio/domain/capabilities.py`
     - `src/game_studio/services/capability_registry.py`
     - `src/game_studio/services/prompts.py`
     - `tests/test_capability_registry.py`
   - Important flow:
     - Model the current JSON shape with Pydantic: registry with `capabilities`, each with `name`, `type`, `description`, optional `relative_path`, `inputs`, `outputs`, `model_profile`, `capabilities`, and use/avoid notes.
     - Reject invalid JSON, duplicate names, unsupported types, missing names, and unsupported model profile values.
     - Provide `available_capability_names()` and `require_capability(name)`.
     - Confirm `project_planner`, `project_plan_reviewer`, `git`, and `messenger` exist before planning starts.
   - Constraints:
     - Do not plan or create non-existent later agents.
     - If registry metadata conflicts with this milestone artifact names, prefer a narrow correction to registry metadata over inventing a new capability.

4. Align prompts for the capabilities used now.
   - Intended behavior:
     - The planner service uses the existing `production_planner.md` prompt for the `project_planner` capability.
     - The reviewer service has a minimal prompt only because the existing registry capability `project_plan_reviewer` is required by this workflow.
   - Likely affected files:
     - `src/game_studio/prompts/agents_tools_definition.json`
     - `src/game_studio/prompts/production_planner.md`
     - `src/game_studio/prompts/planning/project_plan_reviewer.md` or another path matching the registry after alignment
     - `src/game_studio/services/prompts.py`
     - prompt-loader tests
   - Important flow:
     - Add allowlist entries for the exact prompt files.
     - Either update the registry `project_planner.relative_path` to point at `production_planner.md`, or have the service map `project_planner` to that known existing prompt with a clear test.
     - Make artifact names consistent with this milestone: persisted output is `studio/production-plan.json`, not `project-plan.md`.
   - Constraints:
     - Do not create prompt files for `game_designer`, `technical_architect`, `art_director`, `level_designer`, `task_planner`, `qa_reviewer`, or workflow/tool docs not executed now.

5. Add production-plan and review data contracts.
   - Intended behavior:
     - Planner and reviewer outputs are validated structured data before persistence or routing.
   - Likely affected files:
     - `src/game_studio/domain/production_plan.py`
     - `src/game_studio/domain/project.py`
     - `tests/test_production_plan_models.py`
   - Important flow:
     - Add enums:
       - `ProductionTaskStatus`: `pending`, `ready`, `in_progress`, `completed`, `failed`, `blocked`.
       - `PlanReviewVerdict`: `approved`, `changes_requested`.
       - `PlanReviewSeverity`: `critical`, `major`, `minor`.
       - `ProductionPlanReviewStatus`: `pending`, `approved`, `changes_requested`.
       - `ProductionPlanApprovalStatus`: `draft`, `approved`.
     - Add models for `ProductionPlanProject`, `ProductionMilestone`, `ProductionTask`, `ProductionRisk`, `ProductionPlan`, `ProductionPlanDocument`, `PlanReviewFinding`, and `PlanReviewResult`.
     - Validate unique milestone/task IDs, dependency references, dependency symmetry, task milestone references, at least one `ready` task, and non-empty acceptance criteria.
     - Validate every `recommended_capabilities` entry exists in the loaded capability registry before persisting.
   - Constraints:
     - Do not add future runtime state for executing production tasks.
     - Keep all graph state and persisted models JSON-serializable.

6. Extend project metadata and document paths.
   - Intended behavior:
     - `project.json` records the production plan document state after a draft or approved plan exists.
   - Likely affected files:
     - `src/game_studio/domain/project.py`
     - `src/game_studio/services/project_storage.py`
     - `src/game_studio/services/project_workflow.py`
     - storage/workflow tests
   - Important flow:
     - Extend `DocumentType` with `PRODUCTION_PLAN`.
     - Extend `ProjectDocumentPaths` with `production_plan: str = "studio/production-plan.json"`.
     - Add optional `production_plan` document metadata to `ProjectState`, including path, version, review status, approval status, generating agent, created/updated timestamps, approved timestamp, and latest review summary/findings if the chosen model keeps them there.
     - Add `ProjectStage` values for production planning, for example `PRODUCTION_PLAN_DRAFT`, `PRODUCTION_PLAN_APPROVED`, and `PRODUCTION_PLANNING_FAILED`.
     - Add generic safe `read_project_document(project, relative_path)` and `write_project_document(project, relative_path, content)` helpers instead of one-off path code per document.
   - Constraints:
     - `project.json` remains authoritative metadata.
     - The persisted plan body stays in `studio/production-plan.json`.

7. Add planner and reviewer LLM services.
   - Intended behavior:
     - Production planning and review calls are isolated, fakeable, structured-output services.
   - Likely affected files:
     - `src/game_studio/services/production_planner.py`
     - `src/game_studio/services/project_plan_reviewer.py`
     - `tests/test_production_planner_service.py`
     - `tests/test_project_plan_reviewer_service.py`
   - Important flow:
     - `run_project_planner(brief_markdown, capability_registry, previous_plan=None, review_result=None, model_factory=None) -> ProductionPlan`.
     - `run_project_plan_reviewer(brief_markdown, production_plan, capability_registry, model_factory=None) -> PlanReviewResult`.
     - Use `ModelProfile.REASONING` for both because registry entries request reasoning.
     - Use `.with_structured_output(..., method="json_schema")` like `project_brief_creator.py`.
     - Planner revision input includes the previous plan and reviewer requested changes.
     - Structured-output validation errors raise service-specific errors.
   - Constraints:
     - Do not call live LLMs in tests.
     - Do not allow planner output to introduce unavailable capability names.

8. Extend Git service for safe preconditions and approval commit.
   - Intended behavior:
     - The workflow checks branch/status before planning and commits only after human approval.
   - Likely affected files:
     - `src/game_studio/services/git.py`
     - `tests/test_git_service.py`
   - Important flow:
     - Add fixed-command helpers:
       - `get_current_branch(project_path)`.
       - `get_status(project_path)` using `git status --porcelain`.
       - `is_clean(project_path)`.
       - `repository_exists(project_path)` checking `.git` directory or `git rev-parse --is-inside-work-tree`.
     - Return structured `GitCommandResult` or a small structured status result.
     - Keep `commit_all(project_path, "Approve production plan")` as the final approval commit boundary.
   - Constraints:
     - Do not stash, reset, checkout, branch, or repair Git state.
     - Do not execute Git commands from LLM output.

9. Add production-planning graph state and nodes.
   - Intended behavior:
     - The graph deterministically validates, loads inputs, calls planner/reviewer, loops on major/critical reviewer changes up to a limit, persists a draft, pauses for approval, then commits.
   - Likely affected files:
     - `src/game_studio/graph/__init__.py`
     - `src/game_studio/graph/production_planning.py`
     - `src/game_studio/config/project.py`
     - `tests/test_production_planning_graph.py`
   - Important flow:
     - State fields should include `project_id`, `project_path`, `brief_markdown`, `capability_registry`, `production_plan`, `review_result`, `review_iteration_count`, `max_review_iterations`, `human_approved`, `status`, `messages`, and `error`.
     - Nodes:
       - `validate_preconditions`
       - `load_inputs`
       - `project_planner`
       - `project_plan_reviewer`
       - `persist_draft_plan`
       - `wait_for_human_approval`
       - `update_approval_state`
       - `update_diary`
       - `git_commit`
       - `failed`
     - Routing:
       - Failed preconditions end without LLM calls.
       - Reviewer `approved` routes to draft persistence and approval interrupt.
       - Reviewer `changes_requested` with critical/major findings routes back to planner while below the limit.
       - Minor findings may be recorded while routing forward as approved unless the reviewer verdict is explicitly `changes_requested`.
       - Limit reached routes to failed state.
       - Approval resume routes to metadata update, diary update, and Git commit.
     - Use `thread_id = f"{project_id}:production-planning"` in graph config.
     - Compile with SQLite checkpointer under the project `studio/` directory.
   - Constraints:
     - No infinite loops; default `MAX_PRODUCTION_PLAN_REVIEW_ATTEMPTS = 2`.
     - Do not put model clients, subprocess handles, or Streamlit objects in graph state.
     - Side effects before `interrupt()` must be idempotent because LangGraph resumes by re-entering the node.

10. Add workflow service wrapper for UI and tests.
    - Intended behavior:
      - Streamlit and tests call a stable application service instead of graph internals.
    - Likely affected files:
      - `src/game_studio/services/production_planning_workflow.py`
      - `src/game_studio/domain/production_plan.py`
      - workflow tests
    - Important flow:
      - `start_production_planning(project_id, planner=None, reviewer=None, git_service_fakes=None) -> ProductionPlanningResult`.
      - `approve_production_plan(project_id, approved: bool = True, git_commit=None) -> ProductionPlanningResult`.
      - `open_production_plan(project_id) -> ProductionPlanOpenResult` or include plan content in existing `open_project` result if that stays small.
      - The service translates graph outputs/interruption/failures into user-facing result objects.
    - Constraints:
      - Keep business logic out of Streamlit.
      - Do not start production after approval.

11. Persist draft, approval, review, and diary artifacts.
    - Intended behavior:
      - A reviewed draft plan survives Streamlit rerenders and application restart, and an approved plan is committed.
    - Likely affected files:
      - `src/game_studio/services/project_storage.py`
      - `src/game_studio/services/production_planning_workflow.py`
      - `README.md`
      - persistence tests
    - Important flow:
      - Persist `studio/production-plan.json` with metadata, plan, and latest review result.
      - Preserve latest plan and review if the revision limit is reached.
      - After human approval, update approval metadata and append one concise project-local diary entry if the repository has or gains a project diary file. If no project-local diary convention exists, use the smallest explicit artifact such as `studio/implementation-diary.md`.
      - Commit only after approval metadata and diary update persist successfully.
    - Constraints:
      - Do not update `.ai/diary/implementation.md` at runtime for generated projects; that file is repository development diary, not project workspace diary.
      - Do not report success if plan persistence, metadata persistence, diary update, or Git commit fails.

12. Update Streamlit project workspace UI.
    - Intended behavior:
      - `Send to Director` starts production planning for approved briefs.
      - While running, the page shows clear progress/status messages and disables conflicting controls.
      - After reviewer approval, the page shows a readable production-plan view and an `Approve Production Plan` button.
      - After human approval, the page shows committed/approved status and enables `Start Production` as a disabled-no-op or enabled placeholder that does not start production.
    - Likely affected files:
      - `src/game_studio/ui/project_workspace_page.py`
      - `src/game_studio/ui/session.py`
      - `app.py` only if navigation state needs a small update
      - UI/session tests
    - Important flow:
      - Render project brief and production plan as selectable documents once both exist.
      - Use `st.spinner`, `st.status`, or a simple status container around service calls.
      - Refresh project navigation cache after successful planning or approval because `ProjectStage` changes.
    - Constraints:
      - UI invokes services and renders state only.
      - Do not require users to inspect compact raw JSON.

13. Update documentation.
    - Intended behavior:
      - README describes production planning, capability registry, reviewer loop, human approval, Git commit behavior, and out-of-scope production execution.
    - Likely affected files:
      - `README.md`
    - Constraints:
      - Keep documentation clear that `Start Production` does not run a production workflow in this milestone.

## Data Contracts

Add `src/game_studio/domain/capabilities.py`:
- `CapabilityType`: `agent`, `workflow`, `tool`.
- `CapabilityDefinition`.
- `CapabilityRegistry`.

Add `src/game_studio/domain/production_plan.py`:
- `ProductionTaskStatus`.
- `ProductionPlanReviewStatus`.
- `ProductionPlanApprovalStatus`.
- `PlanReviewVerdict`.
- `PlanReviewSeverity`.
- `ProductionPlanProject`.
- `ProductionMilestone`.
- `ProductionTask`.
- `ProductionRisk`.
- `ProductionPlan`.
- `ProductionPlanDocument`.
- `PlanReviewFinding`.
- `PlanReviewResult`.
- `ProductionPlanningStatus`.
- `ProductionPlanningError`.
- `ProductionPlanningResult`.

Update `src/game_studio/domain/project.py`:
- Extend `DocumentType` with `PRODUCTION_PLAN`.
- Extend `ProjectStage` with production-planning states.
- Extend `ProjectDocumentPaths` with `production_plan`.
- Add optional production-plan document state to `ProjectState`.
- Extend `WorkflowErrorCode` or add production-specific error codes if using existing result shape would become ambiguous.

Graph state:
- Prefer a `TypedDict` or Pydantic model with only JSON-serializable fields.
- Include no active clients, open files, subprocess objects, Streamlit objects, or unserializable callables.

Public service interfaces:
- `load_capability_registry() -> CapabilityRegistry`.
- `run_project_planner(...) -> ProductionPlan`.
- `run_project_plan_reviewer(...) -> PlanReviewResult`.
- `start_production_planning(project_id: str, ...) -> ProductionPlanningResult`.
- `approve_production_plan(project_id: str, ...) -> ProductionPlanningResult`.

## Error Handling

- Missing project:
  - Return a visible not-found result before any LLM call.
- Missing or unapproved Project Brief:
  - Return a lifecycle/precondition failure before any LLM call.
- Invalid workspace/project path:
  - Return a storage/precondition failure.
- Missing project Git repository:
  - Return a Git precondition failure.
- Dirty Git working tree:
  - Return a Git precondition failure with status detail; do not stash/reset/checkout.
- Missing or invalid capability registry:
  - Return a precondition failure before any LLM call.
- Missing required capability:
  - Return a precondition failure listing the missing capability.
- Missing API key or unsupported model profile:
  - Return a configuration failure before planner/reviewer calls.
- Provider failure or invalid structured output:
  - Capture as planner/reviewer failure messages and preserve recoverable project state.
- Reviewer changes requested until limit:
  - Loop only while below the configured limit.
- Reviewer changes requested at limit:
  - Persist latest plan/review if available, mark failed/warning state, and do not ask for human approval.
- Draft persistence failure:
  - Do not show approval controls or report ready state.
- Human approval interrupt/resume failure:
  - Keep draft plan visible/recoverable.
- Git commit failure after approval:
  - Do not report workflow completion. Preserve clear error state and avoid destructive rollback unless the implementation can safely restore metadata from the previous persisted project snapshot.

## Tests

- `tests/test_capability_registry.py`
  - valid registry loads,
  - duplicate capability names rejected,
  - invalid JSON rejected,
  - required capabilities are detected,
  - planner uses only registry capability names.

- `tests/test_messenger.py`
  - deterministic helper creates `UserMessage` values,
  - progress/success/error/approval-required messages use expected type/source/text,
  - existing project brief workflow can use the helper without changing message content.

- `tests/test_production_plan_models.py`
  - valid plan validates,
  - duplicate IDs rejected,
  - missing dependency references rejected,
  - asymmetric `blocked_by`/`blocks` rejected,
  - unavailable capability names rejected by service-level validation,
  - at least one task must be `ready`,
  - review verdict and finding severities validate.

- `tests/test_production_planner_service.py`
  - uses `ModelProfile.REASONING`,
  - prompt input contains approved brief and capability registry,
  - revision input contains previous plan and reviewer findings,
  - malformed structured output raises a controlled planner error,
  - unavailable capability output is rejected.

- `tests/test_project_plan_reviewer_service.py`
  - uses `ModelProfile.REASONING`,
  - receives brief, plan, and capability registry,
  - approved verdict validates,
  - changes-requested findings validate,
  - malformed structured output raises a controlled reviewer error.

- `tests/test_git_service.py`
  - current branch helper uses fixed Git arguments,
  - status helper uses fixed Git arguments,
  - clean tree returns clean,
  - dirty porcelain output blocks workflow,
  - no stash/reset/checkout commands are introduced.

- `tests/test_production_planning_graph.py`
  - unapproved brief blocks before planner call,
  - missing brief blocks before planner call,
  - dirty Git blocks before planner call,
  - invalid capability registry blocks before planner call,
  - planner routes to reviewer,
  - approved review routes to draft persistence and human approval interrupt,
  - changes requested routes back to planner,
  - loop stops at configured maximum,
  - human approval routes to metadata update, diary update, and Git commit,
  - workflow does not start production.

- `tests/test_production_planning_workflow.py`
  - approved brief starts workflow successfully with fake planner/reviewer,
  - `studio/production-plan.json` is persisted,
  - project metadata records draft review-approved plan,
  - persisted draft survives re-open/reload,
  - approval commits only after human approval,
  - commit failure is visible and does not report completion,
  - navigation cache refresh can be triggered after stage changes.

- UI/session tests:
  - `Send to Director` calls the workflow only when Project Brief is approved,
  - planning result messages render with correct Streamlit message functions where directly testable,
  - `Approve Production Plan` is shown only for draft plans ready for approval,
  - `Start Production` is unavailable before approval and does not start execution in this milestone.

Default tests must use fakes/mocks and must not call live Gemini APIs.

## Validation Commands

Run after implementation:

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

If the local environment needs the virtual environment executable:

```powershell
.venv\Scripts\python.exe -m pytest --basetemp .pytest-tmp
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
```

Manual UI smoke check:

```powershell
streamlit run app.py
```

Manual verification:
- Create and approve a Project Brief.
- Press `Send to Director`.
- Confirm a progress indicator appears and `studio/production-plan.json` is created.
- Confirm the plan is readable in the project page.
- Approve the production plan.
- Confirm `git log --oneline` in the project root includes `Approve production plan`.
- Confirm `Start Production` appears but does not run production.

## Acceptance Criteria

- [ ] `pyproject.toml` includes the minimal LangGraph dependencies required by the implemented synchronous graph and local checkpointing strategy.
- [ ] The workflow uses the registry capability `project_planner` with the existing `production_planner.md` prompt; no separate unavailable `production_planner` capability is invented.
- [ ] Only the needed missing prompt for the existing `project_plan_reviewer` capability is drafted, if still absent.
- [ ] Capability registry JSON is validated before any planner/reviewer LLM call.
- [ ] Planner/reviewer services use structured output and fakeable model factories.
- [ ] Planner/reviewer services use `ModelProfile.REASONING`.
- [ ] Planner output is rejected if it references unavailable capability names.
- [ ] Project state and persisted plan distinguish reviewer-controlled review status from human-controlled approval status.
- [ ] `studio/production-plan.json` is persisted as JSON and survives Streamlit rerenders/reloads.
- [ ] Precondition failures do not invoke planner/reviewer LLMs and do not overwrite an existing production plan.
- [ ] Dirty Git state blocks planning without stash/reset/checkout.
- [ ] Reviewer changes-requested results loop back to the planner only until the configured maximum.
- [ ] The graph pauses for human approval through a checkpointer-backed interrupt/resume strategy with a stable project thread ID.
- [ ] The approved plan is committed only after human approval with trusted message `Approve production plan`.
- [ ] `Send to Director` starts production planning from the approved Project Brief page.
- [ ] `Approve Production Plan` approves the reviewed draft plan.
- [ ] `Start Production` is enabled or shown only after approval and does not run production in this milestone.
- [ ] User-facing status/progress/failure messages are created through the reusable Messenger helper and stored as existing `UserMessage` values.
- [ ] Business logic remains outside Streamlit UI modules.
- [ ] README documents the production-planning milestone and its boundaries.
- [ ] Tests cover preconditions, routing, bounded loop, structured output validation, persistence, Git safety, messages, UI controls, and no-production-after-approval behavior.

## Risks and Notes

- There is a naming mismatch between the user-created prompt file (`production_planner.md`) and the registry capability (`project_planner`). The implementation should prefer the registry capability name and align metadata/tests around it.
- LangGraph checkpointing adds new dependencies. Keep the first graph explicit and small rather than introducing a generic workflow framework.
- Interrupt nodes must avoid non-idempotent side effects before `interrupt()` because LangGraph re-enters the node on resume.
- The attachment says to validate provider availability before invoking an LLM. Treat missing API key and unsupported model selection as deterministic preconditions; provider runtime failures should still be handled inside planner/reviewer service boundaries.
- Runtime project diary updates should go inside the generated project workspace, not the repository development diary under `.ai/diary/`.
