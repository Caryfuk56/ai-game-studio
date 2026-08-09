# Production Plan Visual Reference and Test Game Continuation

## Goal

Fix the next end-to-end workflow gap found during manual testing:

1. Production plans do not reliably create a `visual_reference_workflow` task, so image generation never starts.
2. The Director later reaches `code_workflow`, but that workflow is still unsupported by the dispatcher, so test projects stop after implementation tasks are created.

The next implementation should make the generated production plan include the visual-reference workflow when visual design exists, and add a bounded test-game continuation path so the workflow can continue past implementation planning.

## Current Findings

### Visual Reference Task Is Not Planned

Current code already has:

- `visual_reference_workflow` in `src/game_studio/prompts/agents_tools_definition.json`,
- `visual-reference.png` and `visual-reference.json` artifact support,
- `start_visual_reference_workflow()` in `src/game_studio/services/visual_reference_workflow.py`,
- dispatcher support for `visual_reference_workflow` in `src/game_studio/services/work_task_dispatch.py`.

But the planner prompt currently says to use `visual_reference_workflow` only when `visual-design.md` explicitly requires a generated reference.

At production-plan creation time, `visual-design.md` does not exist yet. The Project Planner only has the approved Project Brief and capability registry. So it usually cannot know the future visual design contents, and it skips the task.

### Code Workflow Stops Execution

Current dispatcher supports:

- agent capabilities through `execute_work_task()`,
- `visual_reference_workflow` through `start_visual_reference_workflow()`.

It does not support:

- `code_workflow`,
- `qa_workflow`.

So a production plan can reach a valid `code_workflow` task, but executing it returns an unsupported capability error. This matches the manual test result where the run ends around "not implemented coding tasks."

## Scope

In scope:

- deterministic production-plan augmentation for visual-reference tasks,
- prompt/schema/test updates so future generated plans use the visual workflow correctly,
- Director scheduling compatibility for binary visual-reference artifacts,
- initial bounded `code_workflow` implementation for test-game continuation,
- optional first deterministic `qa_workflow` stub if needed to avoid the next immediate unsupported stop,
- UI messages that explain what was created and why the workflow stopped,
- tests that replay the full planned chain through visual reference and test-game continuation using fakes.

Out of scope:

- full autonomous coding agent,
- arbitrary shell-command execution,
- dependency installation,
- real browser QA,
- repair loops,
- cloud deployment,
- generic asset pipeline,
- multi-agent parallel coding.

## Implementation Tasks

### 1. Add Deterministic Visual-Reference Plan Augmentation

Affected files:

- `src/game_studio/services/production_planner.py`
- `src/game_studio/validation/production_plan.py`
- `src/game_studio/prompts/production_planner.md`
- tests for production planner and validation

Tasks:

1. Add a deterministic post-processing step after LLM plan validation and before persistence.
2. Detect whether the plan contains an `art_director` task that outputs `visual-design.md`.
3. If no visual-design producer exists, do not add visual reference work.
4. If a visual-design producer exists and no task outputs `visual-reference.png`, insert a `visual_reference_workflow` production task.
5. The inserted task must:
   - depend on the visual-design producer,
   - require `project-brief.md`, `game-design.md` when available, and `visual-design.md`,
   - output `visual-reference.png` and `visual-reference.json`,
   - use `recommended_capabilities: ["visual_reference_workflow"]`,
   - be `pending` unless all dependencies are empty, which should not happen here.
6. Update task IDs and dependency links safely:
   - preserve existing task order where possible,
   - generate the next unused `TNN` ID,
   - add symmetrical `blocked_by` / `blocks` links.
7. Ensure downstream implementation-planning or code tasks that require visual reference can depend on this task when appropriate.

Recommended rule:

- If a later task already requires `visual-design.md` and is a `task_planner` or `code_workflow` task, add the visual-reference task as an additional dependency only when that later task also requires or can benefit from generated visuals.
- Keep this conservative: do not force `implementation-tasks.json` to depend on `visual-reference.png` unless the inserted visual workflow is expected to produce artifacts for implementation.
- Since `visual_reference_workflow` can decide "not required" and complete with no image, the production task may be planned whenever an Art Director exists. Later tasks should not require `visual-reference.png` unless the plan explicitly needs it.

Acceptance criteria:

- Plans with `art_director -> visual-design.md` gain a `visual_reference_workflow` task.
- Plans without visual design do not gain the task.
- Existing plans that already contain `visual_reference_workflow` are not duplicated.
- Inserted dependencies are symmetrical and pass deterministic validation.
- Tests prove the Director schedules the visual-reference workflow after visual design completes.

### 2. Strengthen Project Planner Prompt

Affected files:

- `src/game_studio/prompts/production_planner.md`
- tests around prompt content where useful

Tasks:

1. Tell the Project Planner that when it includes `art_director`, it should normally include a follow-up `visual_reference_workflow` task after `visual-design.md`.
2. Explain that the visual workflow itself decides whether image generation is actually needed, so adding the workflow after visual design does not force image generation.
3. Show a short JSON example:
   - `T03` creates `visual-design.md`,
   - `T04` uses `visual_reference_workflow`,
   - `T04.blocked_by = ["T03"]`,
   - `T03.blocks` includes `T04`.
4. Keep the instruction not to use visual workflows for games with no visual-design task.

Acceptance criteria:

- Future model outputs are steered toward the correct task graph.
- Prompt examples use `visual-reference.png` and `visual-reference.json`.
- No old `asset_generation` wording returns.

### 3. Support Binary Required Inputs in Director Scheduling

Affected files:

- `src/game_studio/services/director.py`
- `src/game_studio/services/project_storage.py`
- tests for scheduling with `visual-reference.png`

Tasks:

1. Update `required_input_exists()` so binary artifacts such as `visual-reference.png` can satisfy required inputs.
2. Use existing safe project-relative storage helpers.
3. Keep text context collection from trying to read PNG bytes as UTF-8.
4. When `collect_selected_context()` sees a binary artifact, include metadata only, such as:

   ```text
   visual-reference.png exists at studio/visual-reference.png
   ```

5. Do not embed image bytes in normal text-agent context.

Acceptance criteria:

- A task requiring `visual-reference.png` is schedulable when the PNG exists.
- Context collection does not crash on binary artifacts.
- Path traversal rules remain enforced.

### 4. Add Initial Test-Game Code Workflow

Affected files:

- new `src/game_studio/services/code_workflow.py`
- `src/game_studio/services/work_task_dispatch.py`
- `src/game_studio/domain/director.py` only if a new result type is needed
- tests for code workflow execution

Tasks:

1. Add `start_code_workflow(project_id, work_task_id, ...)`.
2. Keep it bounded and deterministic for now.
3. Consume:
   - `implementation-tasks.json`,
   - `game-design.md`,
   - `technical-design.md` when present,
   - `visual-design.md` when present,
   - `visual-reference.png` metadata when present.
4. For the first test-game continuation, create visible generated-game files inside `repository/`:
   - `index.html`,
   - optional `style.css`,
   - optional `game.js`,
   - `README.md`.
5. Persist a studio artifact:

   ```text
   studio/playable-game-build.md
   ```

6. Mark the work task and source production task completed, then continue Director scheduling.
7. Use trusted code templates, not shell commands and not arbitrary LLM-written filesystem paths.
8. If later we want LLM coding, that should be a separate bounded code-agent task.

Recommended initial output:

- A small static HTML/JS test game scaffold that reflects the project title and core concept enough to verify the workflow can continue.
- It does not need to be a final autonomous coding agent result.

Acceptance criteria:

- `code_workflow` is no longer unsupported.
- Executing a `code_workflow` task creates files under `repository/`.
- `playable-game-build.md` is created and visible in the UI documents.
- Director continuation prepares the next task after code workflow completes.
- No shell commands are executed.

### 5. Add Initial QA Workflow Stub If It Is the Next Stop

Affected files:

- new `src/game_studio/services/qa_workflow.py`
- `src/game_studio/services/work_task_dispatch.py`
- tests

Tasks:

1. Add a deterministic `start_qa_workflow()` that checks local generated files only.
2. Verify at minimum:
   - `repository/index.html` exists,
   - `studio/playable-game-build.md` exists,
   - expected repository files are inside the project workspace.
3. Persist:

   ```text
   studio/qa-results.json
   studio/qa-artifacts.md
   ```

4. Mark task completed and continue Director scheduling.

Acceptance criteria:

- `qa_workflow` does not stop as unsupported immediately after code workflow.
- QA output artifacts are valid required inputs for later `qa_reviewer`.
- Failures are readable and logged.

### 6. Improve Unsupported Workflow Messages

Affected files:

- `src/game_studio/services/work_task_dispatch.py`
- UI tests if needed

Tasks:

1. Include:
   - capability name,
   - capability type,
   - active work task ID,
   - whether the dispatcher has an implementation for it.
2. Keep unsupported workflow failures retryable only if the missing implementation can be resolved without changing the production plan. Otherwise mark as controlled blocked/failed with a clear message.

Acceptance criteria:

- User sees "code_workflow is not implemented yet" only if it truly has no executor.
- After this task, `visual_reference_workflow`, `code_workflow`, and `qa_workflow` have explicit dispatch behavior.

### 7. Add End-to-End Offline Workflow Test

Affected files:

- new or existing integration-style tests

Tasks:

1. Build a fake project with:
   - approved brief,
   - production plan containing game design, visual design, visual reference, implementation planning, code workflow, QA workflow.
2. Use fake LLM services for agent outputs.
3. Execute Director/work-task cycles repeatedly until QA outputs exist or a controlled stop is reached.
4. Assert:
   - visual-design task completes,
   - visual-reference workflow task is prepared after visual design,
   - visual-reference workflow can no-op or create an image with fakes,
   - task planner creates `implementation-tasks.json`,
   - code workflow creates repository files and `playable-game-build.md`,
   - QA workflow creates `qa-results.json`,
   - no unsupported workflow error appears before QA.

Acceptance criteria:

- The manual "whole process" path is covered by an offline test.
- The test does not call live Gemini or execute untrusted commands.

## Suggested Order

1. Implement deterministic production-plan augmentation and tests.
2. Fix Director binary artifact handling.
3. Add code workflow executor and dispatch.
4. Add QA workflow executor and dispatch if the new test reaches it.
5. Add the end-to-end offline test.
6. Run full pytest, Ruff check, and format check.

## Done When

- New production plans include `visual_reference_workflow` after visual design when an Art Director task exists.
- The visual-reference task depends on the visual-design task.
- The Director can schedule and execute that workflow.
- Test projects can continue past `implementation-tasks.json` into an initial generated repository and build summary.
- The next unsupported workflow is either implemented or reported as a clear planned boundary.
- All new behavior is covered by deterministic tests.
