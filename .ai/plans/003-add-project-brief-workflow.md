# Add Project Brief Workflow

## Goal

Implement the first end-to-end Agent Game Studio product workflow without LangGraph: create a project from a user game idea, invoke the Director with the `standard` model profile to produce validated structured intake output, persist a deterministic Markdown `project-brief.md` inside a safe project workspace, support bounded brief clarification iterations, list projects from a JSON registry, and display an initial project workspace page.

## Context

Repository finding:
- The working tree is clean at commit `d8c567b 002: LLM settings`.
- Completed plans:
  - `.ai/plans/001-initialize-python-project.md`
  - `.ai/plans/002-add-gemini-settings-page.md`
- Current Streamlit navigation in `app.py` uses `st.navigation` with `Home` and `Settings`.
- Current UI modules:
  - `src/game_studio/ui/streamlit_app.py`
  - `src/game_studio/ui/settings_page.py`
  - `src/game_studio/ui/session.py`
- Current LLM boundary:
  - `src/game_studio/services/llm.py` exposes `get_model(profile, selection=None)` and `test_connection(...)`.
  - `get_model` resolves central config and creates Gemini `ChatGoogleGenerativeAI`.
  - `ModelProfile.STANDARD` exists and must be used for Director analysis.
- Current LLM config:
  - `src/game_studio/domain/llm.py` defines LLM provider/profile/status contracts.
  - `src/game_studio/config/llm.py` centralizes API key loading and model selection.
  - `src/game_studio/config/gemini_models.py` centralizes supported model IDs.
- No project, registry, workspace, prompt, markdown, JSON, path, Director, or storage helpers currently exist.
- Existing `workspaces/.gitkeep` exists; `.gitignore` ignores generated contents under `workspaces/*` while preserving `.gitkeep`.
- Default tests use fake/mocked LLM behavior and must continue not to call live Gemini.

Installed dependency finding:
- `streamlit==1.60.0`
- `langchain-google-genai==4.3.2`
- `langchain-core==1.5.3`
- `pydantic==2.13.4`
- `pytest==9.1.1`
- `ruff==0.15.22`

Implementation diary finding:
- The diary records the initial Python/Streamlit health-check slice and the Gemini-only LLM settings slice.

Documentation verified on 2026-08-02:
- Streamlit 1.60 docs state `st.navigation` must be called from the entrypoint/router, returns a selected page, and that page must be executed with `.run()`: https://docs.streamlit.io/develop/api-reference/navigation/st.navigation
- Streamlit `st.Page` docs support callables as pages and hidden pages via `visibility="hidden"`: https://docs.streamlit.io/develop/api-reference/navigation/st.page
- LangChain `BaseChatModel.with_structured_output` accepts Pydantic schemas and returns a validated Pydantic instance when passed a Pydantic model: https://reference.langchain.com/python/langchain-core/language_models/chat_models/BaseChatModel/with_structured_output
- `ChatGoogleGenerativeAI.with_structured_output` in `langchain-google-genai` supports Pydantic models and recommends `method="json_schema"` for Gemini structured output: https://reference.langchain.com/python/langchain-google-genai/chat_models/ChatGoogleGenerativeAI/with_structured_output
- LangChain Gemini integration docs confirm `ChatGoogleGenerativeAI`, Gemini Developer API, API-key environment setup, `.invoke(...)`, and structured-output support: https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai
- Pydantic v2 docs support `BaseModel`, field validators, and model validation with `model_validate`: https://docs.pydantic.dev/

Assumption:
- Use `workspaces/projects/` as the projects root and `workspaces/projects.json` as the registry file.
- Use `prj_<uuid>` project IDs and project directory names generated only by trusted application code. Do not use title slugs in paths for this slice.
- Use a revision limit of `3` Director attempts per project brief, including the initial request. This is small enough for MVP cost control and clear enough to test.
- Use deterministic Python Markdown rendering from the validated Director result; the LLM provides structured content only.

## Scope

- Add typed project, Director intake, registry, document, and user-facing message contracts.
- Add deterministic input validation for new project requests and feedback before Director calls.
- Add a Director prompt stored outside UI code.
- Add a Director service that uses the existing LLM factory with `ModelProfile.STANDARD` and structured output.
- Add project workspace creation under `workspaces/projects/<project-id>/`.
- Add safe JSON and Markdown filesystem persistence.
- Add a JSON project registry at `workspaces/projects.json`.
- Add deterministic Markdown rendering for `studio/project-brief.md`.
- Add a project workflow/application service that coordinates validation, Director calls, storage, registry updates, status transitions, and user-facing messages.
- Extend Streamlit navigation with:
  - `New Project`
  - `Projects`
  - `Settings`
  - a hidden or session-routed project workspace page when a project is opened.
- Add a `New Project` page supporting initial request and bounded clarification iterations.
- Add a `Projects` page backed by the JSON registry.
- Add an initial project workspace page that renders the project brief and current project status.
- Update tests for input validation, Director output, Markdown rendering, project storage, iteration, listing, and UI-independent logic.
- Update README with project workspace behavior and MVP limitations.

## Out of scope

- LangGraph.
- Product Analyst, Game Designer, Architect, Planner, Coder, Reviewer workflow nodes or agents.
- Generated game repository implementation.
- Git commits for generated projects.
- Database persistence.
- User accounts, auth, or multi-user concurrency support.
- Multiple simultaneous agents.
- Document version history.
- Project deletion, import, export, search, filtering, pagination, or archival.
- Arbitrary chat, natural-language command routing, or general command execution.
- Web research, gameplay feasibility testing, visual assets, level definitions, or technical architecture generation.
- Live LLM calls in default tests.

## Existing code to reuse

- Reuse `ModelProfile.STANDARD` from `src/game_studio/domain/llm.py` for Director analysis.
- Reuse `get_model` and provider error concepts from `src/game_studio/services/llm.py`; do not create a second Gemini client factory.
- Reuse `st.navigation`/`st.Page` pattern from `app.py`.
- Reuse UI session helper style from `src/game_studio/ui/session.py` for selected/open project IDs.
- Reuse current pytest/Ruff configuration.

No existing project storage, registry, Markdown renderer, prompt loader, Director service, path safety helper, or project workflow service was found.

## Proposed changes

1. Add project and intake configuration constants.
   - Affected files:
     - `src/game_studio/config/project.py`
     - optionally `src/game_studio/config/__init__.py`
   - Define:
     - `PROJECTS_ROOT = Path("workspaces/projects")`
     - `PROJECT_REGISTRY_PATH = Path("workspaces/projects.json")`
     - `PROJECT_ID_PREFIX = "prj_"`
     - `PROJECT_ID_PATTERN`
     - `MIN_GAME_REQUEST_LENGTH`
     - `MAX_GAME_REQUEST_LENGTH`
     - `MAX_FEEDBACK_LENGTH`
     - `MAX_BRIEF_REVISION_ATTEMPTS = 3`
   - Keep configuration deterministic and not Streamlit-specific.

2. Add domain contracts.
   - Affected files:
     - `src/game_studio/domain/project.py`
     - optionally update `src/game_studio/domain/__init__.py`
   - Add stable enums:
     - `BriefStatus`: `needs_clarification`, `accepted`, `rejected`
     - `ProjectStatus`: `draft`, `needs_clarification`, `brief_accepted`, `rejected`, `failed`
     - `MessageSource`: `system`, `director`
     - `MessageType`: `info`, `success`, `warning`, `error`
   - Add Pydantic models:
     - `UserMessage`
     - `DirectorBriefResult`
     - `ProjectDocumentPaths`
     - `ProjectState`
     - `ProjectRegistryEntry`
     - `ProjectRegistry`
     - operation result models such as `ProjectCreationResult`, `ProjectUpdateResult`, and `ProjectListResult` if they reduce ambiguity between success, validation failures, provider failures, and persistence failures.
   - Keep models serializable and independent of Streamlit/LangChain objects.

3. Add request and feedback validation.
   - Affected file:
     - `src/game_studio/validation/project.py`
   - Add deterministic validation functions for:
     - initial game request
     - clarification feedback
   - Reject empty, too-short, and overlong input before any Director call.
   - Return structured validation results or raise clear domain exceptions; do not use an LLM for deterministic validation.

4. Add Director prompt.
   - Affected file:
     - `src/game_studio/prompts/director.md`
   - Prompt must:
     - define limited intake responsibility,
     - require structured output matching `DirectorBriefResult`,
     - distinguish `needs_clarification`, `accepted`, and `rejected`,
     - prohibit detailed design/architecture/task planning,
     - keep the brief concise,
     - evaluate whether the request is a plausible computer game concept,
     - ask clarifying questions when needed,
     - avoid claiming factual certainty it cannot establish.

5. Add prompt loading.
   - Affected file:
     - `src/game_studio/services/prompts.py`
   - Provide a small trusted loader for repository prompt files, for example `load_prompt("director.md")`.
   - Restrict prompt names to known filenames or validate paths so prompt loading cannot traverse directories.
   - Use UTF-8 encoding.

6. Add Director service.
   - Affected file:
     - `src/game_studio/services/director.py`
   - Responsibilities:
     - build Director input from original request, current structured brief, previous feedback, and new feedback,
     - call `get_model(ModelProfile.STANDARD)`,
     - call `.with_structured_output(DirectorBriefResult, method="json_schema")`,
     - invoke the structured model,
     - validate/return `DirectorBriefResult`,
     - translate missing API key, auth, model unavailable, rate limit, temporary provider failure, and invalid structured output into application-level results/messages.
   - Do not persist files in the Director service.
   - Provide injection points for tests:
     - fake Director callable, or
     - fake structured model factory/result.
   - Default tests must never call live Gemini.

7. Add Markdown rendering.
   - Affected file:
     - `src/game_studio/services/brief_markdown.py`
   - Render `DirectorBriefResult` deterministically to:
     - `# <Project title>`
     - `## Concept`
     - `## Intended player experience`
     - `## Core requirements`
     - `## Constraints`
     - `## Open questions`
     - `## Recommendations`
     - `## Status`
   - Escape or normalize content sufficiently for Markdown readability, but do not let content affect filenames or paths.
   - Empty lists should render as `- None` or another stable placeholder.

8. Add safe project storage.
   - Affected file:
     - `src/game_studio/services/project_storage.py`
   - Responsibilities:
     - generate safe project IDs, for example `prj_<uuid4 hex>`,
     - validate project IDs with a strict regex,
     - resolve project paths and assert they remain inside `PROJECTS_ROOT`,
     - create:
       - `workspaces/projects/<project-id>/project.json`
       - `workspaces/projects/<project-id>/studio/project-brief.md`
       - `workspaces/projects/<project-id>/repository/`
       - `workspaces/projects/<project-id>/logs/`
     - read/write `project.json`,
     - read/write `studio/project-brief.md`,
     - read/write registry `workspaces/projects.json`,
     - preserve existing unrelated projects and registry entries,
     - handle missing registry as empty registry,
     - report invalid entries without hiding valid entries,
     - report missing project directories safely.
   - Use explicit UTF-8 encoding.
   - Important JSON and Markdown writes should be safe:
     - write to a temp file in the same directory,
     - flush/close,
     - replace with `Path.replace`.
   - Do not overwrite an unrelated project; regenerate IDs if a generated directory already exists.

9. Add project workflow/application service.
   - Affected file:
     - `src/game_studio/services/project_workflow.py`
   - This service coordinates UI-independent behavior:
     - validate initial request,
     - create project workspace only after input validation passes,
     - invoke Director,
     - render and persist `project-brief.md`,
     - persist `project.json`,
     - update registry,
     - append user-facing messages,
     - process follow-up feedback iterations,
     - enforce max revision attempts,
     - ensure accepted status is not returned unless all required persistence succeeded.
   - Recommended public functions:
     - `start_project_brief(request: str, director: DirectorCallable | None = None) -> ProjectWorkflowResult`
     - `revise_project_brief(project_id: str, feedback: str, director: DirectorCallable | None = None) -> ProjectWorkflowResult`
     - `open_project(project_id: str) -> ProjectOpenResult`
     - `list_projects() -> ProjectListResult`
   - The service should map `BriefStatus` to `ProjectStatus`:
     - `needs_clarification` -> `needs_clarification`
     - `accepted` -> `brief_accepted`
     - `rejected` -> `rejected`
   - `failed` should be used only for controlled persistence/provider/validation failures that leave a project in a non-approved state.

10. Add UI session helpers for project workflow.
    - Affected file:
      - `src/game_studio/ui/session.py`
    - Add helpers for selected/open project ID and in-progress project creation state.
    - Store only project IDs and transient input values in `st.session_state`.
    - Do not store generated documents as the source of truth in session state.

11. Extend Streamlit navigation.
    - Affected file:
      - `app.py`
    - Replace current `Home` page with:
      - `New Project`
      - `Projects`
      - `Settings`
      - hidden `Project Workspace` page, or equivalent session-routed callable page.
    - Follow Streamlit 1.60 `st.Page` and `st.navigation` docs.
    - If hidden page navigation is awkward, the Coder may render workspace inside the Projects page after selection, but the user-facing result must still feel like an opened project workspace.

12. Add New Project page.
    - Affected file:
      - `src/game_studio/ui/new_project_page.py`
    - Before submission, show heading/instruction: `Describe the game you want to create`.
    - Include:
      - large text area,
      - submit button,
      - deterministic validation feedback,
      - processing state,
      - user-facing system/Director messages.
    - After the first Director response, show:
      - rendered `project-brief.md`,
      - Director recommendations,
      - open questions,
      - current status.
    - When clarification is required, show feedback text area and submit button.
    - On accepted state, show `Project brief approved.` and a control to open the project workspace.
    - On rejected state, show clear explanation and allow revised input.
    - Streamlit must call project workflow services; it must not perform persistence, prompt assembly, Director calls, or Markdown rendering directly.

13. Add Projects page.
    - Affected file:
      - `src/game_studio/ui/projects_page.py`
    - List registry entries with:
      - title,
      - status,
      - updated time,
      - open action.
    - Handle:
      - no projects/registry missing,
      - invalid registry entries,
      - missing project directories.
    - One invalid project must not hide valid projects.
    - Do not add search/filtering/pagination/deletion.

14. Add Project Workspace page.
    - Affected file:
      - `src/game_studio/ui/project_workspace_page.py`
    - Render:
      - `Project: <title>`
      - current status,
      - document selector or simple document nav with only `Project brief` active,
      - rendered Markdown content loaded from workspace,
      - brief revision command/feedback area only when status allows revisions,
      - user-facing messages.
    - Hide future document placeholders unless they can be shown without misleading inactive controls.
    - Do not implement general command routing.

15. Update import tests and documentation.
    - Affected files:
      - `tests/test_imports.py`
      - `README.md`
    - README should document:
      - local JSON registry/project metadata,
      - workspace layout,
      - creating a new project,
      - brief clarification iterations,
      - opening existing projects,
      - project/brief statuses,
      - local single-user MVP limitations and no concurrent multi-user guarantees.

## Data contracts

Add `src/game_studio/domain/project.py`.

Enums:

- `BriefStatus(StrEnum)`
  - `NEEDS_CLARIFICATION = "needs_clarification"`
  - `ACCEPTED = "accepted"`
  - `REJECTED = "rejected"`
- `ProjectStatus(StrEnum)`
  - `DRAFT = "draft"`
  - `NEEDS_CLARIFICATION = "needs_clarification"`
  - `BRIEF_ACCEPTED = "brief_accepted"`
  - `REJECTED = "rejected"`
  - `FAILED = "failed"`
- `MessageSource(StrEnum)`
  - `SYSTEM = "system"`
  - `DIRECTOR = "director"`
- `MessageType(StrEnum)`
  - `INFO = "info"`
  - `SUCCESS = "success"`
  - `WARNING = "warning"`
  - `ERROR = "error"`

Pydantic models:

- `UserMessage`
  - `source: MessageSource`
  - `type: MessageType`
  - `text: str`
  - `created_at: datetime`
- `DirectorBriefResult`
  - `title: str`
  - `concept_summary: str`
  - `intended_player_experience: str`
  - `detected_requirements: list[str]`
  - `detected_constraints: list[str]`
  - `open_questions: list[str]`
  - `recommendations: list[str]`
  - `status: BriefStatus`
  - `status_reason: str`
  - Validate title/content lengths and list sizes.
- `ProjectDocumentPaths`
  - `brief: str = "studio/project-brief.md"`
- `ProjectState`
  - `project_id: str`
  - `title: str`
  - `original_user_request: str`
  - `user_feedback: list[str]`
  - `brief_status: BriefStatus`
  - `project_status: ProjectStatus`
  - `current_director_result: DirectorBriefResult | None`
  - `document_paths: ProjectDocumentPaths`
  - `revision_attempts: int`
  - `messages: list[UserMessage]`
  - `created_at: datetime`
  - `updated_at: datetime`
- `ProjectRegistryEntry`
  - `project_id: str`
  - `title: str`
  - `status: ProjectStatus`
  - `directory_name: str`
  - `created_at: datetime`
  - `updated_at: datetime`
- `ProjectRegistry`
  - `projects: list[ProjectRegistryEntry]`
- Result models as needed:
  - include `success: bool`, optional `project`, optional `brief_markdown`, `messages`, and error/status fields.

Validation rules:
- Project IDs must match a strict trusted pattern such as `^prj_[a-f0-9]{32}$`.
- Registry entries must not contain document bodies or secrets.
- Document paths are relative, fixed, and controlled by code.

## Error handling

- Missing API key:
  - Director workflow returns a user-facing error message and does not mark the brief accepted.
- Unsupported/unavailable model:
  - Translate to a user-facing Director/provider error and leave project status non-approved.
- Provider auth/rate-limit/temporary failures:
  - Return controlled messages; do not expose raw provider payloads or API keys.
- Invalid structured LLM output:
  - Return controlled failure; do not parse free-form text as fallback.
- Invalid user input:
  - Reject before creating a project or calling Director.
- Maximum revision attempts reached:
  - Return a controlled warning/error and prevent additional Director calls for that project until the user restarts.
- Project directory creation failure:
  - Return a controlled storage error; do not report creation success.
- JSON read/write failure:
  - Return a controlled storage error; do not mark accepted unless all required writes succeed.
- Markdown write failure:
  - Do not update project/registry to approved; surface document persistence failure.
- Corrupted registry:
  - For listing, preserve valid entries where possible and report invalid entries in messages.
  - For writes, avoid overwriting unrecoverable data silently. The Coder should either preserve the original corrupted file and fail safely or write only after parsing succeeds.
- Missing registered project directory:
  - Show a safe warning for that entry and continue listing other projects.
- Path traversal:
  - Reject any external/raw project ID that fails validation or resolves outside `PROJECTS_ROOT`.

## Tests

Add or update tests. Use `tmp_path` or monkeypatched project paths rooted inside the test temp directory. Default tests must use fake Director responses and no live Gemini calls.

- `tests/test_project_validation.py`
  - empty request rejected before Director call,
  - too-short request rejected,
  - overlong request rejected,
  - valid request reaches the Director service.

- `tests/test_director_service.py`
  - accepted result validates,
  - clarification result validates,
  - rejected result validates,
  - malformed structured output handled as failure,
  - Director uses `ModelProfile.STANDARD`,
  - previous result and feedback are included for revision calls.

- `tests/test_brief_markdown.py`
  - structured results render expected sections,
  - accepted/clarification/rejected statuses render clearly,
  - user-controlled content cannot affect output path,
  - empty lists render stable placeholders.

- `tests/test_project_storage.py`
  - workspace created inside configured root,
  - project IDs are safe and unique,
  - invalid/traversal project IDs are rejected,
  - metadata persists to `project.json`,
  - brief persists to `studio/project-brief.md`,
  - registry updates,
  - unrelated registry entries are preserved,
  - failed write does not produce approved project status.

- `tests/test_project_workflow.py`
  - valid initial request creates project, writes brief, updates registry,
  - clarification status stores project and allows feedback,
  - accepted status persists only after document/state/registry writes succeed,
  - rejected status does not continue to later stages,
  - feedback produces updated brief,
  - revision count increments,
  - max revision count terminates the loop without a Director call,
  - original request/current brief/feedback are passed to Director.

- `tests/test_projects_listing.py`
  - missing registry returns empty list,
  - empty registry handled,
  - valid projects listed,
  - invalid registry entry reported without hiding valid entries,
  - missing project directory reported safely.

- `tests/test_imports.py`
  - import new domain/config/validation/service/UI modules.

Streamlit page tests:
- Optional and secondary. Do not use them instead of service-level tests.

Fakes/mocks:
- Fake Director callable returning `DirectorBriefResult`.
- Monkeypatch `get_model` or inject fake structured model; no default live Gemini API calls.
- Monkeypatch project paths to temp directories.

## Validation commands

Run after implementation:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

If the local `python` launcher remains unavailable in this environment, use:

```powershell
.venv\Scripts\python.exe -m pytest --basetemp .pytest-tmp
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
```

Manual UI smoke check:

```powershell
streamlit run app.py
```

Optional live Director check:
- Configure `GOOGLE_API_KEY`.
- Run the UI.
- Create a test project from a small game idea.
- Confirm `workspaces/projects/<project-id>/studio/project-brief.md` and `project.json` are created.

## Acceptance criteria

- [ ] No LangGraph, database, generated-game repository implementation, or later studio agents are added.
- [ ] Streamlit navigation includes `New Project`, `Projects`, and `Settings`.
- [ ] A project workspace page can be opened for an existing project.
- [ ] Initial request validation rejects empty, too-short, and overlong input before any Director call.
- [ ] Valid project requests invoke the Director using `ModelProfile.STANDARD`.
- [ ] Director prompt is stored outside UI code.
- [ ] Director output is validated as structured Pydantic data, not parsed from Markdown.
- [ ] Brief statuses are represented by explicit typed values: `needs_clarification`, `accepted`, `rejected`.
- [ ] Markdown `studio/project-brief.md` is rendered deterministically from structured Director output.
- [ ] Project files are stored under `workspaces/projects/<project-id>/` with `project.json`, `studio/project-brief.md`, `repository/`, and `logs/`.
- [ ] `workspaces/projects.json` lists projects without storing secrets or full generated documents.
- [ ] Project IDs are generated by trusted code, validated, and cannot traverse outside the projects root.
- [ ] JSON and Markdown writes use explicit UTF-8 and safe write/replace behavior.
- [ ] Accepted projects are not reported approved until project metadata, brief Markdown, and registry updates succeed.
- [ ] Clarification feedback iterations pass original request, current structured brief, previous feedback, and new feedback to the Director.
- [ ] Maximum revision attempts are enforced with a controlled result.
- [ ] Projects page handles missing/empty/corrupted registry entries and missing project directories without hiding valid projects.
- [ ] User-facing messages use the typed message contract.
- [ ] Default tests cover validation, Director output, Markdown, storage, iteration, listing, and UI-independent behavior without live LLM calls.
- [ ] README documents workspace storage, project creation, iterations, opening projects, statuses, and MVP local JSON limitations.

## Risks and notes

- This is the first workflow-like slice but intentionally does not use LangGraph. Keep orchestration in one small application service and expect a later task to migrate or wrap it.
- Filesystem JSON persistence is local and single-user. It is not safe for concurrent multi-user writes; document this clearly.
- `workspaces/*` is ignored, so generated project files will not be committed by default. Tests should use temp paths rather than the real workspace.
- The Director service depends on structured model output. Invalid or unparseable output must fail visibly rather than falling back to regex or Markdown parsing.
- Streamlit hidden page routing can be awkward with dynamic project IDs. A session-selected project ID is acceptable for this MVP if path validation happens in services.
- The existing `get_model` raises `RuntimeError` on missing API key, while `test_connection` returns structured results. The Director workflow should catch this and translate it to a user-facing message; do not let it crash Streamlit.
