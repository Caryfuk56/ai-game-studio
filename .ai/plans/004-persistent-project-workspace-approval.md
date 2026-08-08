# Persistent Project Workspace And Brief Approval

## Goal

Transform the current prototype into a persistent, project-oriented studio where the configured workspace root is durable, each project is an independent Git repository outside the Agent Studio repository, Project Brief generation is handled by the renamed `project_brief_creator`, and Project Brief approval is a separate user-controlled lifecycle step.

This task ends after the Project Brief is approved and the placeholder `Send to Director` action becomes enabled. Do not implement Director orchestration or later studio stages.

## Context

Repository finding:
- `.ai/plans/003-add-project-brief-workflow.md` has already been implemented as a first non-LangGraph intake slice.
- Existing project domain contracts live in `src/game_studio/domain/project.py`.
- Existing workspace and registry persistence lives in `src/game_studio/services/project_storage.py`.
- Existing brief workflow coordination lives in `src/game_studio/services/project_workflow.py`.
- Existing LLM intake service is still named `director` in `src/game_studio/services/director.py`, `src/game_studio/prompts/director.md`, tests, UI labels, README text, and type names.
- Existing Markdown rendering in `src/game_studio/services/brief_markdown.py` does not include frontmatter.
- Existing project workspaces contain `project.json`, `studio/project-brief.md`, `repository/`, and `logs/`, but not the required project-root `.gitignore` and `README.md`.
- Existing project creation does not initialize Git or commit the initial structure.
- Existing `ProjectStatus.BRIEF_ACCEPTED` currently means the LLM accepted the brief. The new task requires LLM analysis status and user approval status to remain independent.
- Existing Settings page only stores model selection in Streamlit session state. No durable app settings service or workspace-root setting exists.
- Existing project storage uses hard-coded `workspaces/projects` and `workspaces/projects.json` under the Agent Studio repository.
- Existing navigation lists static pages via `st.navigation`; project entries are not built from a workspace-backed cache.
- Existing tests cover validation, storage, listing, workflow, Director service, Markdown rendering, settings helpers, and imports.

Implementation diary finding:
- The diary records the initial Python/Streamlit health slice, Gemini settings slice, and first project brief workflow slice.

Assumption:
- Store application settings in a local JSON file under the Agent Studio repository, for example `.ai-game-studio/settings.json`, because workspace root itself cannot hold the setting before it is configured. This is application configuration, not generated project content.
- Keep project directory names equal to trusted generated project IDs for now. The registry display title may use project metadata title.
- Use standard library `subprocess.run([...], shell=False, ...)` in a small Git service with hard-coded commands. Do not route through an LLM or accept arbitrary Git commands.
- Use one project as the selected active project in Streamlit session state, while persisted project state remains authoritative on disk.

Depends on:
- `.ai/plans/003-add-project-brief-workflow.md`

## Scope

- Rename the current intake agent from Director to `project_brief_creator` throughout code, prompts, tests, docs, UI text, and result/error naming where the name refers to brief creation.
- Add persistent application settings for workspace root configuration.
- Store projects under `<workspace_root>/projects/` and registry at `<workspace_root>/projects.json`.
- Extend project workspace creation with required root files and independent Git initialization.
- Add project metadata fields for separate Project Brief analysis and approval statuses.
- Add Markdown frontmatter for generated Project Briefs.
- Add explicit Project Brief approval workflow and commit the approved brief.
- Lock approved Project Briefs against revision in current services and UI.
- Add disabled `Send to Director` UI control until approval, then enable it with no workflow action.
- Add project selection/navigation backed by a cached registry scan that can be refreshed after project creation and approval.
- Update tests and README for persistence, settings, Git, lifecycle, and approval behavior.

## Out of scope

- Director orchestration.
- LangGraph.
- Game Designer, Architect, Planner, Coder, Reviewer workflow execution.
- Generated game implementation inside project `repository/`.
- Reopening or unapproving approved Project Briefs.
- Document diffing, document history browser, or generic document framework.
- Project deletion beyond cache invalidation hooks that are easy to reuse later.
- Multi-user concurrency controls or locking.
- Abstract storage providers, database persistence, plugin systems, or general Git provider wrappers.
- Live LLM calls in default tests.

## Existing code to reuse

- Extend `src/game_studio/domain/project.py` rather than creating competing project models.
- Extend `src/game_studio/services/project_storage.py` for workspace-root aware paths, project root files, frontmatter write support where appropriate, and registry persistence.
- Extend `src/game_studio/services/project_workflow.py` for start, revise, approve, open, and list operations.
- Reuse `src/game_studio/services/brief_markdown.py` as the deterministic Markdown renderer and add frontmatter there or in a nearby narrow helper.
- Rename and reuse the existing `src/game_studio/services/director.py` behavior as `src/game_studio/services/project_brief_creator.py`.
- Rename and reuse `src/game_studio/prompts/director.md` as `src/game_studio/prompts/project_brief_creator.md`.
- Reuse `src/game_studio/services/prompts.py` allowlisted prompt loading and update `KNOWN_PROMPTS`.
- Reuse Streamlit page structure in `app.py`, `new_project_page.py`, `projects_page.py`, `project_workspace_page.py`, `settings_page.py`, and session helper style in `ui/session.py`.
- Reuse current fake callable testing pattern from `tests/project_fixtures.py` and workflow tests.

No existing Git service, durable settings persistence helper, frontmatter helper, or navigation cache helper was found.

## Proposed changes

1. Add durable application settings.
   - Intended behavior:
     - Workspace root can be configured from Settings and survives Streamlit restart.
     - If unset, use the existing local default only as a fallback: `workspaces`.
     - Project storage always derives `projects_root` and registry path from the active settings.
   - Likely affected files:
     - `src/game_studio/domain/settings.py`
     - `src/game_studio/services/settings_storage.py`
     - `src/game_studio/config/project.py`
     - `src/game_studio/ui/settings_page.py`
     - `tests/test_app_settings.py`
     - `tests/test_ui_settings.py`
   - Important flow:
     - `SettingsState.workspace_root` stores the root directory as a string.
     - `settings_storage.load_settings()` returns defaults if the settings file is missing.
     - `settings_storage.save_settings()` validates the path, writes atomically, and returns a controlled result or raises a settings error translated by the UI.
   - Constraints:
     - Do not store API keys in this settings file.
     - Do not store workspace root only in `st.session_state`.
     - Do not create projects under the Agent Studio repository once a user-configured root exists.

2. Make project storage workspace-root aware.
   - Intended behavior:
     - Project paths use `<workspace_root>/projects/<project-id>/`.
     - Registry uses `<workspace_root>/projects.json`.
     - Listing and opening projects work after application restart.
   - Likely affected files:
     - `src/game_studio/services/project_storage.py`
     - `src/game_studio/config/project.py`
     - `tests/test_project_storage.py`
     - `tests/test_projects_listing.py`
   - Important flow:
     - Replace hard-coded `PROJECTS_ROOT` and `PROJECT_REGISTRY_PATH` usage with functions that resolve from `settings_storage.load_settings()`.
     - Keep testability by allowing tests to inject or monkeypatch a workspace root without writing real user settings.
   - Constraints:
     - Validate the configured workspace root before writes.
     - Reject traversal project IDs exactly as today.
     - Keep registry lightweight; do not duplicate Markdown or structured brief bodies there.

3. Rename the intake agent to `project_brief_creator`.
   - Intended behavior:
     - The current LLM responsible for Project Brief creation is no longer named Director anywhere user-facing or code-facing when referring to this intake role.
   - Likely affected files:
     - `src/game_studio/services/director.py` -> `src/game_studio/services/project_brief_creator.py`
     - `src/game_studio/prompts/director.md` -> `src/game_studio/prompts/project_brief_creator.md`
     - `src/game_studio/services/prompts.py`
     - `src/game_studio/services/project_workflow.py`
     - `src/game_studio/domain/project.py`
     - `src/game_studio/ui/new_project_page.py`
     - `src/game_studio/ui/project_workspace_page.py`
     - tests currently named or importing `director`
     - `README.md`
   - Important flow:
     - Rename service types/errors/functions to names such as `ProjectBriefCreatorResult`, `ProjectBriefCreatorError`, `run_project_brief_creator`, and `build_project_brief_creator_input` where practical.
     - Preserve behavior: use `ModelProfile.STANDARD`, structured Pydantic output, bounded input, and fakeable model factory.
   - Constraints:
     - Do not introduce the future Director service in this task.
     - Avoid compatibility shims unless needed to keep the change small; update imports directly.

4. Split Project Brief lifecycle statuses.
   - Intended behavior:
     - LLM-generated analysis status is independent from user-controlled approval status.
     - A brief can have `analysis_status=accepted` and `approval_status=draft` until the user presses `Accept`.
   - Likely affected files:
     - `src/game_studio/domain/project.py`
     - `src/game_studio/services/project_workflow.py`
     - `src/game_studio/services/brief_markdown.py`
     - UI project pages
     - workflow/storage/Markdown tests
   - Important flow:
     - Rename current `BriefStatus` to `BriefAnalysisStatus` or add the new enum while migrating usages.
     - Add `BriefApprovalStatus` with `DRAFT = "draft"` and `APPROVED = "approved"`.
     - Update `ProjectState` to store document states, at minimum Project Brief state with both statuses.
     - `ProjectStatus` or `current_stage` should reflect broad lifecycle stages, not LLM acceptance alone.
   - Constraints:
     - Do not derive approval status from Markdown frontmatter.
     - Do not allow revision after `approval_status=approved`.

5. Add Project Brief frontmatter.
   - Intended behavior:
     - Every generated `studio/project-brief.md` includes YAML-style frontmatter with document metadata.
   - Likely affected files:
     - `src/game_studio/services/brief_markdown.py`
     - `tests/test_brief_markdown.py`
   - Required metadata:
     - `document_type: project_brief`
     - `version`
     - `analysis_status`
     - `approval_status`
     - `created`
     - `updated`
     - `generating_agent: project_brief_creator`
   - Recommended additional metadata:
     - `project_id`
     - `project_title`
     - `revision_attempts`
   - Constraints:
     - Keep frontmatter deterministic and generated from project metadata plus the structured brief result.
     - Application logic should update/read `project.json`; frontmatter is for human-readable artifact metadata.

6. Extend project workspace creation and initial files.
   - Intended behavior:
     - New project directory contains `project.json`, `studio/project-brief.md`, `repository/`, `logs/`, `.gitignore`, and `README.md`.
   - Likely affected files:
     - `src/game_studio/services/project_storage.py`
     - `src/game_studio/services/project_workflow.py`
     - `tests/test_project_storage.py`
     - `README.md`
   - Important flow:
     - Create project root files immediately after workspace allocation.
     - Root `.gitignore` should ignore transient logs/artifacts as appropriate while preserving studio documents and metadata.
     - Root `README.md` should identify the project and note that generated game source will live under `repository/`.
   - Constraints:
     - Do not write generated game implementation files.
     - Do not use the project title as an unsafe path segment.

7. Add a narrow Git service and project commits.
   - Intended behavior:
     - Project creation runs `git init` in the project root and commits initial structure as `Initialize project`.
     - User approval commits Project Brief changes as `Approve Project Brief`.
   - Likely affected files:
     - `src/game_studio/services/git.py`
     - `src/game_studio/services/project_workflow.py`
     - `tests/test_git_service.py`
     - `tests/test_project_workflow.py`
   - Important flow:
     - Use hard-coded command argument lists only:
       - `git init`
       - `git add .`
       - `git commit -m <trusted message>`
     - Capture exit code, stdout, stderr, and translate failures into controlled workflow errors.
     - Configure test Git identity locally in temp repos if required, or fake the Git service at workflow boundaries.
   - Constraints:
     - Never execute Git commands generated by the LLM.
     - Do not claim local Git is a secure sandbox.
     - On Git initialization failure, report project creation failure. If cleanup is implemented, only remove the newly allocated project path after verifying it is inside the configured workspace root; otherwise leave it with clear failure metadata/message.

8. Add explicit approval workflow.
   - Intended behavior:
     - User presses `Accept` only when Project Brief approval is `draft` and analysis status is `accepted`.
     - Approval updates metadata, frontmatter, registry/current stage, and creates the approval Git commit.
     - Approved Project Briefs are locked against further revision.
   - Likely affected files:
     - `src/game_studio/services/project_workflow.py`
     - `src/game_studio/domain/project.py`
     - `src/game_studio/ui/new_project_page.py`
     - `src/game_studio/ui/project_workspace_page.py`
     - `tests/test_project_workflow.py`
   - Recommended public function:
     - `approve_project_brief(project_id: str, git: GitCallable | None = None) -> ProjectWorkflowResult`
   - Important flow:
     - Read authoritative `project.json`.
     - Verify `analysis_status == accepted`.
     - Verify `approval_status == draft`.
     - Update approval to `approved`, update timestamps and document state.
     - Re-render frontmatter/body and persist Markdown.
     - Persist metadata and registry.
     - Commit approval with trusted message.
   - Constraints:
     - If any persistence step or Git commit fails, return controlled failure and do not report approval success.
     - Revision feedback must reject approved briefs before any LLM call.

9. Update New Project and Project Workspace pages.
   - Intended behavior:
     - Before generation, show instruction text, game idea textarea, and submit button.
     - Once a draft brief exists, hide or disable the original creation textarea for that in-progress project.
     - Show rendered Project Brief, recommendations, open questions, analysis status, and approval status.
     - Show revision feedback only while approval status is `draft`.
     - Show an enabled `Accept` button only when approval is `draft` and analysis status is `accepted`.
     - Show `Send to Director` disabled until approval, then enabled but no-op with a clear "not implemented in this milestone" message if clicked.
   - Likely affected files:
     - `src/game_studio/ui/new_project_page.py`
     - `src/game_studio/ui/project_workspace_page.py`
     - `src/game_studio/ui/session.py`
   - Constraints:
     - Streamlit must call services; it must not edit JSON, Markdown, frontmatter, or Git directly.
     - This is revision feedback for the current document, not a chat UI.

10. Add project navigation cache.
    - Intended behavior:
      - At app start or first render, scan the configured workspace registry for navigation entries.
      - Refresh cached entries after project creation, project approval, and manual refresh if implemented.
      - Avoid full filesystem or registry scan on every page render.
    - Likely affected files:
      - `src/game_studio/services/project_navigation.py`
      - `src/game_studio/ui/session.py`
      - `app.py`
      - `src/game_studio/ui/projects_page.py`
      - `tests/test_project_navigation.py`
    - Important flow:
      - Cache lightweight registry entries in Streamlit session state or a small UI helper, while persisted registry remains authoritative.
      - Display project metadata title when available; fall back to directory/project ID.
    - Constraints:
      - Do not implement project deletion.
      - Do not hide invalid registry warnings from the Projects page.

11. Update documentation.
    - Intended behavior:
      - README accurately describes workspace-root setting, project structure, lifecycle, approval, Git commits, registry, and MVP limitations.
    - Likely affected files:
      - `README.md`
      - optionally `.env.example` only if a non-secret environment default is added.
    - Constraints:
      - Documentation must state that Director workflow is not implemented yet.
      - Documentation must distinguish Project Brief analysis status from approval status.

## Data contracts

Add or update domain models in `src/game_studio/domain/project.py`:

- `BriefAnalysisStatus`
  - `ACCEPTED = "accepted"`
  - `NEEDS_CLARIFICATION = "needs_clarification"`
  - `REJECTED = "rejected"`
- `BriefApprovalStatus`
  - `DRAFT = "draft"`
  - `APPROVED = "approved"`
- `ProjectStage`
  - At minimum values such as `BRIEF_DRAFT`, `BRIEF_APPROVED`, `FAILED`; use this if it is clearer than stretching `ProjectStatus`.
- `DocumentType`
  - `PROJECT_BRIEF = "project_brief"` if useful for metadata/frontmatter.
- `ProjectBriefDocumentState`
  - `document_type`
  - `path`
  - `version`
  - `analysis_status`
  - `approval_status`
  - `generating_agent`
  - `created_at`
  - `updated_at`
  - optional `approved_at`
- `ProjectState`
  - Keep existing serializable fields.
  - Replace or supplement `brief_status` with `project_brief: ProjectBriefDocumentState`.
  - Keep `current_project_brief_result` or equivalent structured result for revision context.
  - Include `current_stage`.
- `ProjectRegistryEntry`
  - `id` or existing `project_id`
  - `title`
  - `workspace`
  - `created`
  - `updated`
  - `current_stage`
  - No document body.
- `ProjectBriefCreatorResult`
  - Rename from `DirectorBriefResult`, with `status: BriefAnalysisStatus`.

Add settings contracts in `src/game_studio/domain/settings.py`:

- `AppSettings`
  - `workspace_root: str`
  - optional model selection only if the implementation chooses to persist existing model choices in the same settings file. If this is added, preserve existing session-state behavior as UI state and keep model validation through existing LLM config.
- `SettingsResult` if needed for controlled UI messages.

Add Git result contracts in `src/game_studio/domain/git.py` or directly in `services/git.py` if small:

- `GitCommandResult`
  - `success`
  - `command`
  - `return_code`
  - `stdout`
  - `stderr`

Do not introduce a generic document inheritance hierarchy for one Project Brief document.

## Error handling

- Invalid workspace root:
  - Settings save rejects empty, relative-if-not-supported, inaccessible, or file-path values with a clear message.
- Inaccessible workspace:
  - Project creation/listing returns a controlled storage/settings error.
- Project already exists:
  - Storage raises/returns a controlled error; ID generation retries only for generated ID collisions.
- JSON corruption:
  - Registry listing should report issues and preserve valid entries when possible.
  - Project opening should fail clearly if `project.json` cannot validate.
  - Writes should not silently overwrite corrupted registry data unless parsing succeeded.
- Markdown/frontmatter write failure:
  - Do not mark brief approved or report creation success unless required writes succeeded.
- Git initialization or commit failure:
  - Return controlled project workflow failure with sanitized stderr.
  - Do not proceed to later lifecycle success states.
- LLM/provider failure:
  - Existing behavior should remain controlled through project workflow messages after rename.
- Approved brief revision:
  - `revise_project_brief` rejects before calling `project_brief_creator`.
- Approval when analysis status is not `accepted`:
  - `approve_project_brief` rejects with a validation/lifecycle error.
- Approval when already approved:
  - Return an idempotent non-destructive result or controlled warning; do not create extra approval commits.

## Tests

Add or update tests with `tmp_path`, monkeypatching, and fakes. Default tests must not call live Gemini.

- `tests/test_app_settings.py`
  - missing settings file returns default workspace root,
  - saved workspace root survives reload,
  - invalid workspace root is rejected,
  - settings writes are atomic enough to avoid partial JSON on normal failure paths.

- `tests/test_project_storage.py`
  - project paths derive from configured workspace root,
  - registry lives at `<workspace_root>/projects.json`,
  - workspace creation writes `project.json`, `studio/project-brief.md`, `repository/`, `logs/`, `.gitignore`, and `README.md`,
  - unsafe project IDs remain rejected,
  - registry remains lightweight and excludes document body.

- `tests/test_project_brief_creator_service.py`
  - renamed service imports and uses `ModelProfile.STANDARD`,
  - prompt loader uses `project_brief_creator.md`,
  - structured result statuses validate,
  - revision input includes original request, current brief, previous feedback, and new feedback,
  - malformed structured output is handled.

- `tests/test_brief_markdown.py`
  - frontmatter is present,
  - frontmatter includes document type, version, analysis status, approval status, timestamps, generating agent, project ID, and title,
  - body remains human-readable,
  - approved frontmatter updates without requiring Markdown parsing.

- `tests/test_git_service.py`
  - git init/add/commit use fixed argument lists and explicit cwd,
  - successful init and commit return success,
  - non-zero exit code returns failure details,
  - timeout or missing git executable is translated into controlled failure.

- `tests/test_project_workflow.py`
  - valid initial request creates project under configured workspace root,
  - initial structure commit happens before Project Brief approval,
  - LLM `accepted` produces `analysis_status=accepted` and `approval_status=draft`,
  - Project Brief approval updates metadata, frontmatter, registry/current stage, and runs approval commit,
  - `Accept` fails when analysis status is `needs_clarification` or `rejected`,
  - revision feedback is allowed while draft,
  - revision feedback is rejected after approval before any LLM call,
  - failed approval write or Git commit does not report approval success.

- `tests/test_projects_listing.py`
  - restart persistence: loading from disk after clearing session/cache returns registry entries and project metadata,
  - missing/corrupted registry behavior remains controlled,
  - missing project directory is reported without hiding valid projects.

- `tests/test_project_navigation.py`
  - navigation entries are built from the configured workspace root,
  - cache is reused between renders,
  - cache refresh occurs after project creation and approval,
  - display name prefers metadata title and falls back safely.

- `tests/test_ui_settings.py`
  - Settings page exposes workspace root value through service helpers,
  - model selection tests continue to pass.

- `tests/test_imports.py`
  - update renamed imports and add new settings/Git/navigation modules.

## Validation commands

Run after implementation:

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

If this environment needs the local virtual environment executable:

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
- Configure a workspace root on Settings.
- Restart Streamlit and verify the workspace root remains configured.
- Create a project and verify files appear under `<workspace_root>/projects/<project-id>/`.
- Verify `git log --oneline` in the project root contains `Initialize project`.
- Accept an LLM-accepted Project Brief and verify `git log --oneline` contains `Approve Project Brief`.
- Verify `Send to Director` is disabled before approval and enabled after approval but does not start a Director workflow.

## Acceptance criteria

- [ ] The current intake agent is consistently renamed to `project_brief_creator` in code, prompt loading, tests, UI text, and README where it refers to Project Brief creation.
- [ ] Settings lets the user configure a workspace root directory, and that setting survives application restart.
- [ ] New projects are created under `<workspace_root>/projects/<project-id>/`, not inside the Agent Studio repository after a workspace root is configured.
- [ ] Registry lives at `<workspace_root>/projects.json` and contains only lightweight navigation metadata.
- [ ] Each project has authoritative `project.json` metadata including ID, title, timestamps, current stage, and Project Brief document state.
- [ ] Each project directory contains `project.json`, `studio/project-brief.md`, `repository/`, `logs/`, `.gitignore`, and `README.md`.
- [ ] Each project is initialized as an independent Git repository.
- [ ] Project creation creates an initial trusted commit with message `Initialize project`.
- [ ] Project Brief Markdown contains frontmatter with required document metadata.
- [ ] Analysis status values are controlled by the LLM and limited to `accepted`, `needs_clarification`, and `rejected`.
- [ ] Approval status values are controlled by the user and limited to `draft` and `approved`.
- [ ] LLM `accepted` no longer implies user approval.
- [ ] `Accept` is enabled only for draft briefs whose analysis status is `accepted`.
- [ ] Accepting a brief updates metadata, frontmatter, registry/current stage, and commits with message `Approve Project Brief`.
- [ ] Approved briefs cannot be revised in this iteration.
- [ ] `Send to Director` is visible, disabled before approval, and enabled after approval without implementing Director orchestration.
- [ ] Project navigation/listing is backed by the configured workspace root and avoids rescanning on every render.
- [ ] Project list, selected project, Project Brief content, metadata, statuses, and navigation can be restored after restarting Streamlit.
- [ ] Business logic for settings, storage, Git, frontmatter, lifecycle, and approval is outside Streamlit.
- [ ] Default tests cover workspace root persistence, project creation, registry, metadata, Git, frontmatter, lifecycle transitions, approval, restart persistence, navigation cache refresh, and locked approved documents.
- [ ] README documents the new workspace root, project structure, lifecycle, approval workflow, Git behavior, registry, and out-of-scope Director workflow.

## Risks and notes

- This plan intentionally changes existing status semantics. The Coder should migrate tests alongside code so `accepted` is clearly only analysis, not user approval.
- Git commits may fail on machines without configured user identity. Prefer local per-project test configuration or a fake Git callable in workflow tests; production behavior should surface the failure clearly.
- Settings persistence is local single-user JSON. Do not overbuild concurrency controls for this milestone.
- Frontmatter should be generated and updated deterministically. Avoid introducing a Markdown parser unless it is necessary; `project.json` remains the source of truth.
- Dynamic project navigation in Streamlit can get clunky. A cached Projects page plus selected project session ID is acceptable if it reloads from persistent registry and refreshes after changes.
