# Initial Visual Reference Generation Workflow

## Goal

Add the first bounded visual reference generation workflow for projects that need generated visual references. The workflow must decide whether a visual reference is required, generate a visual prompt, call the configured Gemini image model, QA the generated image, persist the approved reference in the project workspace, and expose the result in the UI.

This plan intentionally does not create a generic media engine. It adds only the services, prompts, state, persistence, and UI needed for the first visual-reference workflow.

## Documentation Findings

Use Google Gemini image-generation models, not Imagen defaults.

Official Gemini image-generation documentation identifies the current Nano Banana image models as:

- `gemini-3.1-flash-lite-image`: fastest and cheapest image model.
- `gemini-3.1-flash-image`: general-purpose Gemini image model with stronger quality and reference support.
- `gemini-3-pro-image`: premium image model.

The Gemini docs also show image generation through the Gemini API `interactions` endpoint and SDK method `client.interactions.create`, returning image bytes as base64 output image data.

Default image model for this implementation:

```text
gemini-3.1-flash-lite-image
```

Reason: it is the cheapest suitable current Gemini image model for a first MVP visual reference. Keep `gemini-3.1-flash-image` and `gemini-3-pro-image` as selectable alternatives.

Do not default to legacy or deprecated preview image models. Google's Gemini changelog and deprecations documentation list the Gemini 3 image models as the GA/current replacement line and mark older preview image models as deprecated or shut down.

Sources:

- https://ai.google.dev/gemini-api/docs/image-generation
- https://ai.google.dev/gemini-api/docs/changelog
- https://ai.google.dev/gemini-api/docs/deprecations

## Scope

In scope:

- image-model configuration and Settings UI support,
- capability registry updates for visual-reference workflow components,
- asset-requirement decision from `visual-design.md`,
- Graphic Prompt Writer structured output,
- Gemini image generation service boundary,
- Graphic QA structured verdict,
- bounded retry loop with at most 2 regenerations,
- human fallback state,
- persistence of generated image artifacts inside the project workspace,
- UI display for visual reference images,
- Director/work-task dispatch for workflow capabilities,
- deterministic tests with fake model/image providers.

Out of scope:

- generic multi-asset pipeline,
- sprite sheet or animation generation,
- image editing workflow,
- arbitrary user-uploaded media library,
- autonomous dependency installation outside normal project dependency updates,
- redesigning Production Planner, Director, or generic work-task execution beyond the required dispatch point,
- live image model tests in the default test suite.

## Existing System Fit

Use current patterns already present in the repository:

- `src/game_studio/config/llm.py` and `src/game_studio/config/gemini_models.py` for model configuration style.
- `src/game_studio/domain/capabilities.py` and `src/game_studio/services/capability_registry.py` for capability definitions.
- `src/game_studio/services/work_task_prompt_builder.py` for reusable artifact/context prompt assembly.
- `src/game_studio/services/project_storage.py` for project-local artifact persistence.
- `src/game_studio/services/work_task_reviewer.py` as the closest review-result pattern.
- `src/game_studio/services/director.py` and `src/game_studio/services/work_task_execution.py` for task state and Director continuation behavior.
- `src/game_studio/ui/project_workspace_page.py` for project workspace actions and artifact display.

Do not add files that are never consumed. Every persisted file below must be readable by workflow code, UI code, or tests.

## Target Workspace Artifacts

Persist visual-reference artifacts under the project workspace:

```text
<workspace-root>/<project-directory>/
    studio/
        visual-reference.png
        visual-reference.json
        visual-reference-state.json
        visual-reference-candidates/
            attempt-01.png
            attempt-02.png
            attempt-03.png
```

Artifact purpose:

- `visual-reference.png`: approved image used by later production tasks.
- `visual-reference.json`: approved-image metadata, including model, prompt, QA result, dimensions if available, created timestamp, and approval source.
- `visual-reference-state.json`: resumable workflow state, latest attempt, status, retry count, last error, and human fallback fields.
- `visual-reference-candidates/*.png`: generated candidates needed for QA review, human approval, and debugging.

Do not write image artifacts outside the project workspace. Do not let LLM output choose filesystem paths.

## Implementation Tasks

### 1. Add Gemini Image Model Configuration

Affected files:

- `src/game_studio/config/image_models.py`
- `src/game_studio/domain/settings.py`
- `src/game_studio/services/settings_storage.py`
- `src/game_studio/ui/settings_page.py`
- tests for settings/model validation

Tasks:

1. Add `ImageModelOption` and supported Gemini image model constants.
2. Set `DEFAULT_IMAGE_MODEL_ID = "gemini-3.1-flash-lite-image"`.
3. Add image model validation helper.
4. Extend persisted app settings with an `image_model` field.
5. Keep settings backward-compatible when older settings files do not contain `image_model`.
6. Add a Settings selectbox for the image-generation model.
7. Keep text model selection behavior unchanged unless existing settings architecture requires a shared helper.

Acceptance criteria:

- default settings include `gemini-3.1-flash-lite-image`,
- invalid image model IDs are rejected,
- old settings files load successfully and receive the default image model,
- Settings UI can save and reload the selected image model.

### 2. Add Visual Reference Domain Contracts

Affected files:

- `src/game_studio/domain/visual_reference.py`
- tests for model validation

Tasks:

1. Define structured contracts for:
   - `VisualAssetRequirementDecision`,
   - `GraphicPromptResult`,
   - `ImageGenerationRequest`,
   - `ImageGenerationResult`,
   - `GraphicQaFinding`,
   - `GraphicQaResult`,
   - `VisualReferenceWorkflowState`,
   - `VisualReferenceWorkflowResult`.
2. Use enums for stable statuses and error codes.
3. Bound list/string lengths where practical.
4. Make all persisted models JSON-serializable.

Acceptance criteria:

- invalid status/error values are rejected,
- required prompt and QA fields cannot be omitted,
- workflow state can be serialized and deserialized without Streamlit or provider objects.

### 3. Add Binary Project Artifact Helpers

Affected files:

- `src/game_studio/services/project_storage.py`
- tests for binary persistence and path safety

Tasks:

1. Add binary-safe helpers for project-local artifact reads/writes, for example:
   - `write_project_binary(project_id, relative_path, data)`,
   - `read_project_binary(project_id, relative_path)`,
   - `project_binary_exists(project_id, relative_path)`.
2. Reuse the existing project path resolution and traversal protection.
3. Restrict call sites to trusted application-provided paths.
4. Ensure parent directories are created only inside the resolved project workspace.

Acceptance criteria:

- PNG bytes can be written and read back,
- traversal attempts are rejected,
- `studio/visual-reference.png` is openable from UI code,
- helper behavior is covered by tests.

### 4. Update Capability Registry and Prompts

Affected files:

- `src/game_studio/prompts/agents_tools_definition.json`
- `src/game_studio/prompts/graphic_prompt_writer.md`
- `src/game_studio/prompts/graphic_qa.md`
- optionally `src/game_studio/prompts/visual_asset_requirement.md`
- production planner prompt/tests if capability examples are validated there

Tasks:

1. Add only these new capabilities:
   - `graphic_prompt_writer` as an agent,
   - `graphic_qa` as an agent,
   - `visual_reference_workflow` as a workflow,
   - `image_generator` as a tool.
2. Define the workflow capability as producing `visual-reference.png` and `visual-reference.json`.
3. Define required inputs as `visual-design.md` plus relevant project context artifacts, not arbitrary repository paths.
4. Update production-planner prompt/examples so it assigns `visual_reference_workflow` only when generated visual references are needed.
5. Do not invent unrelated agents.

Acceptance criteria:

- capability registry loads with the new definitions,
- Production Planner validation recognizes the new capabilities,
- planner examples do not require visual-reference tasks for projects that do not need generated image references.

### 5. Add Asset Requirement Decision Service

Affected files:

- `src/game_studio/services/visual_asset_requirement.py`
- prompt file if separated
- tests with fake structured model

Tasks:

1. Read `visual-design.md` and enough project context to determine whether generated visual reference is necessary.
2. Use a cheap text model with structured output.
3. Return a deterministic result shape with:
   - `required`,
   - `reason`,
   - `recommended_reference_type`,
   - `warnings`.
4. Treat missing `visual-design.md` as a controlled precondition failure.
5. Do not call the image model when `required` is false.

Acceptance criteria:

- no visual-design artifact returns a readable controlled error,
- no-image-required decision completes without image API calls,
- image-required decision proceeds to prompt writing.

### 6. Add Graphic Prompt Writer

Affected files:

- `src/game_studio/services/graphic_prompt_writer.py`
- `src/game_studio/prompts/graphic_prompt_writer.md`
- tests with fake structured model

Tasks:

1. Reuse existing message/prompt-building patterns where possible.
2. Build context from `game-design.md`, `visual-design.md`, and other relevant approved artifacts already in the workspace.
3. Produce structured output for:
   - image prompt,
   - negative prompt or exclusions,
   - aspect ratio,
   - image size,
   - intended use,
   - visual consistency notes.
4. Validate model-specific constraints:
   - default lite image model uses `1K`,
   - allowed aspect ratios come from the Gemini image-generation API docs,
   - prompt cannot request generated UI text unless explicitly needed.

Acceptance criteria:

- valid prompt writer output can be passed directly to image generation request creation,
- invalid aspect ratio/image size is rejected before the provider call,
- generated prompt is persisted into workflow state for debugging.

### 7. Add Gemini Image Generation Provider Boundary

Affected files:

- `src/game_studio/services/image_generation.py`
- dependency file if `google-genai` is not already available
- tests with fake provider

Tasks:

1. Add a provider interface/protocol so tests do not call the live API.
2. Implement Gemini provider using the official Gemini API image-generation path.
3. Use the configured `image_model` from settings.
4. Convert returned base64 image data into bytes.
5. Persist candidate images to:

   ```text
   studio/visual-reference-candidates/attempt-XX.png
   ```

6. Normalize provider failures into controlled error codes and readable messages.
7. Log failures to the project log folder without prompt secrets or API keys.

Acceptance criteria:

- live provider is isolated behind a small boundary,
- tests use fake image bytes,
- provider timeout/not-found/invalid-output errors produce readable workflow errors,
- no generated image is written outside the project workspace.

### 8. Add Graphic QA

Affected files:

- `src/game_studio/services/graphic_qa.py`
- `src/game_studio/prompts/graphic_qa.md`
- tests with fake structured model

Tasks:

1. Review the generated candidate image against `visual-design.md`, the prompt, and project constraints.
2. Use structured output with verdicts such as:
   - `approved`,
   - `changes_requested`,
   - `failed`.
3. Include findings with severity, reason, and suggested correction.
4. Keep QA bounded and deterministic around retry decisions:
   - approved means promote candidate,
   - changes requested can retry while attempts remain,
   - failed or max attempts reached enters human fallback.

Acceptance criteria:

- approved QA promotes candidate to the approved artifact,
- blocking QA findings trigger retry while attempts remain,
- max retry exhaustion creates human fallback state with readable reason.

### 9. Implement LangGraph Visual Reference Workflow

Affected files:

- `src/game_studio/graph/visual_reference.py`
- `src/game_studio/services/visual_reference_workflow.py`
- tests for graph routing/state persistence

Tasks:

1. Create a small LangGraph state for the workflow.
2. Implement nodes:
   - load context,
   - decide asset requirement,
   - write graphic prompt,
   - generate image,
   - QA image,
   - persist approved reference,
   - enter human fallback,
   - complete without reference.
3. Implement deterministic routing:
   - missing inputs -> controlled failure,
   - no reference required -> complete without image,
   - QA approved -> persist approved artifact,
   - QA changes requested and attempts remain -> retry,
   - attempts exhausted -> human fallback.
4. Persist `visual-reference-state.json` after each meaningful state change.
5. Use existing project logs for workflow failures.

Acceptance criteria:

- graph never retries more than 2 regenerations,
- workflow state survives a rerun,
- final approved reference writes `visual-reference.png` and metadata,
- no-reference-needed completion does not create unused candidate files.

### 10. Integrate Workflow Capability Dispatch

Affected files:

- `src/game_studio/services/work_task_execution.py`
- possibly new `src/game_studio/services/work_task_dispatch.py`
- `src/game_studio/ui/project_workspace_page.py`
- tests for dispatch

Tasks:

1. Add a single reusable dispatch function for executing the active work task.
2. Dispatch by capability type/name:
   - agent/analytical tasks use existing work-task execution,
   - `visual_reference_workflow` uses the visual reference workflow service,
   - unsupported workflows return a controlled unsupported-capability error.
3. Keep Director continuation behavior consistent with existing completed tasks.
4. Do not make Streamlit decide workflow rules directly.

Acceptance criteria:

- UI calls the dispatcher instead of assuming every work task is analytical Markdown output,
- `visual_reference_workflow` does not hit the Markdown-only analytical executor,
- unsupported workflow capabilities fail visibly and retryably.

### 11. Add UI Artifact Display and Human Fallback Controls

Affected files:

- `src/game_studio/ui/project_workspace_page.py`
- reusable UI helper if the project already has artifact components
- tests for UI helper logic where practical

Tasks:

1. Display approved `visual-reference.png` when it exists.
2. Display latest candidate image when workflow state is waiting for human fallback.
3. Add controls for:
   - approving the current candidate,
   - saving a correction/replacement prompt for a later generation attempt.
4. Ensure generated PNG files are openable from the UI, similar to `Project Brief` and `production-plan.json`.
5. Show readable status, model, attempt count, and last error/reason.

Acceptance criteria:

- user can see the image that was generated,
- user can manually approve a candidate after QA fallback,
- approved image appears in project artifact/navigation UI,
- UI does not create artifacts by itself.

### 12. Add Logging and User-Readable Errors

Affected files:

- `src/game_studio/services/visual_reference_workflow.py`
- existing project log helpers
- tests for error result shape

Tasks:

1. Log each operation with:
   - project ID,
   - work task ID,
   - workflow step,
   - model ID,
   - attempt number,
   - status,
   - error code when failed.
2. Return concise UI messages that explain what failed and what to do next.
3. Include provider error summaries but never log API keys, full environment variables, or full prompt payloads.

Acceptance criteria:

- provider failure is visible in the UI,
- detailed diagnosis is available in project logs,
- workflow failure does not silently disappear on rerun.

### 13. Tests

Add or update tests for:

- image model default is `gemini-3.1-flash-lite-image`,
- image model selection persists through settings,
- capability registry includes `graphic_prompt_writer`, `graphic_qa`, `visual_reference_workflow`, and `image_generator`,
- Production Planner can reference `visual_reference_workflow` only with valid capabilities/artifacts,
- no visual reference needed path completes without image generation,
- visual reference needed path calls prompt writer, image generator, and QA,
- generated candidate PNG is persisted under `studio/visual-reference-candidates/`,
- QA approval promotes candidate to `studio/visual-reference.png`,
- QA rejection retries up to the configured maximum,
- max retries enters human fallback state,
- human approval promotes the latest candidate,
- binary storage rejects traversal,
- UI/document artifact listing can open/display PNG artifacts,
- workflow capability dispatch bypasses Markdown-only analytical execution,
- provider failures produce readable errors and project log entries.

Default tests must not call the live Gemini API.

## Acceptance Checklist

- The image model is configurable and defaults to the current cheapest suitable Gemini image model.
- Visual-reference generation runs only when project visual direction requires it.
- The workflow uses LangGraph for conditional routing and retry/fallback state.
- Generated images and metadata are persisted inside the project workspace.
- `visual-reference.png` is visible/openable in the project UI.
- Provider/model failures are visible and logged.
- The Director can execute a `visual_reference_workflow` capability without treating it as Markdown analytical work.
- All new persisted files are consumed by workflow, UI, or tests.
- Relevant unit tests pass without live network/model calls.
