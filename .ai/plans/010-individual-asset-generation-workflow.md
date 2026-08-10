# Individual Asset Generation Workflow

## Goal

Extend the visual production pipeline so an approved visual reference can drive generation of the individual image assets required by the game.

The implementation should identify required assets, persist a structured manifest, generate and review assets sequentially with bounded retries, expose approved assets in the UI, and integrate the workflow into the Director pipeline before game-code generation starts.

## Context

Repository findings:

- `visual_reference_workflow` already performs the image pipeline shape needed here: requirement decision, `graphic_prompt_writer`, configured Gemini `image_generator`, `graphic_qa`, retries, human fallback, persisted candidates, approved image metadata, messages, logs, and Director continuation.
- `graphic_prompt_writer` and `graphic_qa` are currently worded for visual-reference images, but their service boundaries already accept a `WorkTaskSpec` and project context, so they can be generalized for individual asset tasks without creating duplicate agents.
- `ImageGenerationRequest` currently contains only prompt, negative prompt, aspect ratio, image size, and model ID. It does not expose reference-image input, so asset generation cannot yet pass the approved visual reference through the provider boundary.
- `agents_tools_definition.json` contains `graphic_prompt_writer`, `graphic_qa`, `visual_reference_workflow`, `image_generator`, and `messenger`, but it does not contain `asset_task_creator` or `asset_production_workflow`.
- Director scheduling is based on immutable approved production tasks in `production-plan.json`, with runtime progress in `studio/execution-state.json` and prepared work tasks in `studio/work-tasks.json`.
- The project page already renders project documents, images, repository source files, active work-task controls, stored work-task rerun controls, and visual-reference human-review controls.
- Production-plan artifact names must be simple artifact names such as `asset-manifest.json`; repository paths such as `repository/public/assets/key.png` should live in the asset manifest and work-task output metadata, not in production task `required_inputs`.

Assumption:

- For this milestone, generated individual assets are raster image files, primarily PNG. SVG/vector asset generation and code integration of those assets are separate work unless already represented as a deterministic repository file write.

User-confirmed planning decision:

- Add a controlled debug/testing UI action that can insert the asset-production task into the approved production plan before game generation starts. This is intentionally for developing and testing newly added pipeline stages without regenerating a whole project from scratch.

## Scope

Implement:

- `asset_task_creator` capability and prompt.
- Asset manifest domain models and deterministic validation.
- Asset-production workflow service that reuses the existing visual image-generation loop.
- Reference-image support in the image provider boundary, with explicit unsupported-model/provider handling.
- Asset-specific prompt and QA context using the existing `graphic_prompt_writer` and `graphic_qa` services.
- Sequential asset execution with initial attempt plus two regenerations.
- Human approval/regeneration fallback for the current asset.
- Director dispatch and production-plan integration for `asset_production_workflow`.
- A debug-only project-page button to insert the asset-production task before code generation for existing test projects.
- UI display for `asset-manifest.json`, asset state, candidates, and approved repository asset images.
- Tests using fakes, not live image calls.

## Out of Scope

Do not implement:

- Parallel image generation.
- Sprite-sheet generation.
- Animation generation.
- Audio generation.
- Automatic image cropping/resizing/post-processing beyond existing provider parameters.
- Replacing the approved visual reference.
- Multiple visual references.
- Multiple image providers.
- Automatic placement of generated assets into source code.
- A generic digital asset manager.
- Untrusted shell command execution.

## Existing Code To Reuse

- `src/game_studio/services/visual_reference_workflow.py` for workflow shape, retry policy, failure persistence, logs, messages, and Director continuation.
- `src/game_studio/services/graphic_prompt_writer.py` for structured prompt generation.
- `src/game_studio/services/graphic_qa.py` for multimodal image QA.
- `src/game_studio/services/image_generation.py` for the configured Gemini image-generation provider boundary.
- `src/game_studio/services/visual_asset_requirement.py` for the existing pattern of a text agent that decides image requirements.
- `src/game_studio/services/messenger.py` for user-facing workflow messages.
- `src/game_studio/services/director.py`, `director_storage.py`, `work_task_dispatch.py`, and `workflow_task_runtime.py` for work-task state, scheduling, dispatch, and completion patterns.
- `src/game_studio/services/project_storage.py` for safe project-relative writes and repository file path validation.
- `src/game_studio/ui/project_workspace_page.py` for document rendering, active workflow controls, and debug/rerun controls.
- Existing tests around visual reference, production-plan validation, work-task dispatch, Director scheduling, and UI display behavior.

No suitable existing asset-manifest model exists; add a focused model rather than overloading `VisualReferenceWorkflowState`.

## Proposed Changes

### 1. Add Asset Domain Contracts

Affected files:

- new `src/game_studio/domain/visual_assets.py`
- tests, likely `tests/test_visual_asset_manifest.py`

Add Pydantic models for:

- `AssetManifest`
- `AssetManifestStatus`
- `AssetTask`
- `AssetTaskStatus`
- `AssetAttempt`
- `AssetApprovalSource`
- `AssetProductionWorkflowState`
- `AssetProductionErrorCode`

The manifest should persist at:

```text
studio/asset-manifest.json
```

Candidate images and attempt metadata should persist under:

```text
studio/asset-candidates/<asset-id>/attempt-NN.png
studio/asset-candidates/<asset-id>/attempt-NN.json
```

Approved asset files should persist to application-controlled repository paths from the validated manifest, for example:

```text
repository/public/assets/items/brass-key.png
repository/public/assets/rooms/dark-library.png
```

The manifest is the source of truth for which assets are pending, running, completed, failed, or waiting for human review. Do not use filesystem scanning to decide workflow progress.

### 2. Add Deterministic Asset Manifest Validation

Affected files:

- new `src/game_studio/validation/visual_assets.py`
- `src/game_studio/services/project_storage.py` if a reusable public repository-path validator is needed
- tests

Validate:

- asset IDs are unique and stable, such as `ASSET-001`,
- output paths are unique,
- each output path stays inside `repository/`,
- path traversal and unsafe segments are rejected,
- every asset has a name, type, purpose/description, and output path,
- duplicate asset definitions are rejected by normalized name plus purpose/type,
- unsupported asset types fail clearly,
- only application code decides final filesystem paths.

Supported initial types should be small and explicit, for example:

- `sprite`
- `icon`
- `background`
- `ui_image`
- `texture`
- `reference_detail`

The validator should reject unsupported vector/code/procedural-only assets unless the Coder intentionally maps them to a supported raster output type with a clear reason.

### 3. Add Asset Task Creator Agent

Affected files:

- new `src/game_studio/prompts/asset_task_creator.md`
- `src/game_studio/prompts/agents_tools_definition.json`
- new `src/game_studio/services/asset_task_creator.py`
- tests, likely `tests/test_asset_task_creator.py`

Add `asset_task_creator` as a text agent. It receives:

- `visual-design.md`,
- `game-design.md`,
- approved `visual-reference.json`,
- project brief context when helpful.

It returns a raw structured manifest proposal only. It must not generate images, redesign the visual direction, or invent new gameplay scope.

The service must validate the raw output through the deterministic manifest validator before persistence.

The prompt must explicitly tell the agent:

- include only assets genuinely required by the approved design,
- skip elements intended for CSS, Canvas primitives, geometry, text, procedural effects, or existing reusable visuals,
- do not choose arbitrary filesystem roots,
- use simple target hints only; application code normalizes those into repository output paths,
- return an empty manifest when no generated image assets are required.

### 4. Generalize Prompt Writer And QA Context

Affected files:

- `src/game_studio/prompts/graphic_prompt_writer.md`
- `src/game_studio/prompts/graphic_qa.md`
- `src/game_studio/services/graphic_prompt_writer.py`
- `src/game_studio/services/graphic_qa.py`
- tests for both services

Keep one reusable `graphic_prompt_writer` and one reusable `graphic_qa`.

Update prompt wording so the same services can handle:

- `intended_use = visual_reference`
- `intended_use = game_asset`

For asset tasks, context must include:

- the asset manifest entry,
- visual design,
- game design context,
- approved visual-reference metadata,
- prior QA requested corrections for retries,
- a note that style consistency must follow the immutable approved reference.

For Graphic QA, extend the multimodal input builder so it can optionally include the approved visual reference image alongside the candidate image. The QA prompt should clearly label which image is the immutable reference and which image is the candidate asset.

### 5. Extend Image Generation Boundary For Reference Images

Affected files:

- `src/game_studio/domain/visual_reference.py` or the new shared visual image domain model
- `src/game_studio/services/image_generation.py`
- tests for provider request construction and unsupported behavior

Extend `ImageGenerationRequest` with optional reference-image data, for example:

- `reference_image_bytes`
- `reference_image_mime_type`
- `reference_image_path`
- `reference_required`

The workflow should pass `studio/visual-reference.png` as the reference when the asset requires style consistency.

Provider behavior:

- If the configured image model/provider supports image conditioning, send the reference image through the provider API.
- If reference input is required but the provider/model cannot support it, stop with a clear workflow error and human-readable message.
- Do not silently drop the reference image.
- Keep model IDs from Settings and `config/image_models.py`; do not hardcode live model names in workflow code.

Tests should use fake providers and assert the reference image is present on asset-generation requests.

### 6. Implement Asset Production Workflow

Affected files:

- new `src/game_studio/services/asset_production_workflow.py`
- new or reused constants for paths
- `src/game_studio/services/work_task_dispatch.py`
- tests, likely `tests/test_asset_production_workflow.py`

Add `start_asset_production_workflow(project_id, work_task_id, ...)`.

Preconditions:

- active work task exists and is assigned `asset_production_workflow`,
- `visual-design.md` exists,
- `game-design.md` exists,
- approved visual-reference metadata exists,
- approved visual-reference image exists when required,
- image model setting validates,
- no other conflicting asset-production workflow is running,
- project workspace and repository output paths are writable.

Workflow:

1. Mark the work task in progress.
2. Read or create `studio/asset-manifest.json`.
3. If no manifest exists, call `asset_task_creator`, validate the manifest, and persist it.
4. If the manifest has no assets, mark manifest completed and complete the work task with `asset-manifest.json`.
5. Select the first pending or retryable asset in manifest order.
6. Build a temporary asset-focused `WorkTaskSpec` or context object for `graphic_prompt_writer`.
7. Generate one candidate image using the configured image model and approved visual reference when required.
8. Persist the candidate under `studio/asset-candidates/...`.
9. Run `graphic_qa` with the candidate and approved visual reference.
10. On approval, write the approved image to the validated repository output path, update asset metadata, and continue to the next asset.
11. On changes requested, retry until the initial attempt plus two regenerations have been used.
12. After final rejection, set that asset and the work task to `waiting_for_human_review`.
13. When all required assets are completed, set manifest status to `completed`, mark the work task and source production task completed, append diary/log entries, add output files, and run Director continuation.

The first implementation may process multiple assets in one call as long as it is sequential and bounded by the manifest size and retry limits. If the Coder chooses one asset per call for UI responsiveness, the Director/work-task state must remain explicit and resumable.

### 7. Add Human Fallback Operations

Affected files:

- `src/game_studio/services/asset_production_workflow.py`
- `src/game_studio/ui/project_workspace_page.py`
- tests

Add service operations similar to visual-reference approval:

- approve the latest candidate for the current asset,
- request another generation for the current asset with human correction text.

The human action must affect only the current asset. It must not modify `visual-reference.png` or global visual direction.

On human approval:

- copy the latest candidate to the asset output path,
- update manifest status and approval metadata,
- complete the current asset,
- continue sequentially or finish the work task when all assets are approved.

### 8. Integrate With Production Planner And Director

Affected files:

- `src/game_studio/prompts/agents_tools_definition.json`
- `src/game_studio/prompts/production_planner.md`
- `src/game_studio/services/production_planner.py`
- `src/game_studio/validation/production_plan.py`
- `src/game_studio/services/director.py`
- `src/game_studio/services/work_task_dispatch.py`
- tests around production-plan augmentation and scheduling

Register `asset_production_workflow` as a workflow capability with:

- inputs: `project-brief.md`, `game-design.md`, `visual-design.md`, `visual-reference.png`, `visual-reference.json`
- outputs: `asset-manifest.json`

Register `asset_task_creator` as an agent capability with:

- inputs: `game-design.md`, `visual-design.md`, `visual-reference.json`
- outputs: `asset-manifest.json`

Update the Project Planner prompt so future plans can include:

```text
Art Director -> Visual Reference -> Asset Production -> Implementation
```

when generated game image files are likely required.

Add deterministic production-plan augmentation for plans that contain `visual_reference_workflow` and an implementation/code stage but omit `asset_production_workflow`, using conservative rules:

- do not add asset production when there is no visual-reference workflow,
- do not duplicate existing asset-production tasks,
- insert the task after visual reference,
- block `code_workflow` tasks behind asset production when the implementation would otherwise start before asset production,
- use `asset-manifest.json` as the production-plan artifact, not repository asset paths,
- keep dependency links symmetrical and pass existing deterministic validation.

Because `asset_production_workflow` can complete with an empty manifest, this insertion creates a safe checkpoint without forcing image generation for games whose visual design later says assets are not needed.

### 9. Add Debug/Test Queue Insertion Button

Affected files:

- new service, likely `src/game_studio/services/asset_production_debug.py`, or a small function inside `asset_production_workflow.py` if it remains focused
- `src/game_studio/ui/project_workspace_page.py`
- tests

Add a clearly labeled debug/development control on the project page, for example:

```text
Debug: Insert Asset Production Before Game Generation
```

Behavior:

- only show or enable after production plan approval,
- require visual design and approved visual reference,
- reject if a different work task is currently `in_progress`,
- reject if `code_workflow` has already completed or `playable-game-build.md` exists,
- allow insertion when the next code task is only ready/pending but has not run,
- insert a single `asset_production_workflow` production task into `production-plan.json`,
- increment the production-plan document version and update timestamps,
- merge/update `execution-state.json` so the new task is tracked,
- clear or move a ready-but-not-running code task out of active selection if needed,
- block code generation behind the inserted asset-production task,
- create or schedule the corresponding work task through the normal Director path.

This debug action is intentionally a controlled migration for test projects where the pipeline was generated before this stage existed. It must not create synthetic work tasks with fake source IDs outside the production plan.

### 10. Make Assets Openable In The UI

Affected files:

- `src/game_studio/ui/project_workspace_page.py`
- tests for document options/rendering where practical

Extend document options to include:

- `asset-manifest.json`,
- approved asset images listed in the manifest,
- candidate images for assets waiting on human review,
- asset metadata JSON files if persisted separately.

Repository image files under `repository/...` should render with `st.image` when the path is validated and listed by trusted manifest or work-task output metadata.

The UI should show an asset-production panel for active or waiting asset tasks:

- manifest status,
- current asset ID/name/type,
- output path,
- attempts,
- last QA summary/findings,
- latest candidate preview,
- approve candidate button,
- regeneration feedback text area/button.

### 11. Improve Messages And Logs

Affected files:

- `src/game_studio/services/asset_production_workflow.py`
- `src/game_studio/services/messenger.py` only if existing helpers cannot express the needed details
- project log writing through `append_project_log`

Emit readable user messages for:

- asset production starting,
- manifest creation,
- no assets required,
- selected asset,
- model name,
- whether the approved visual reference is supplied,
- attempt count,
- QA approval or requested corrections,
- human-review stop,
- all assets completed,
- Director continuation result.

Persist technical failures to a dedicated log:

```text
logs/asset-production.log
```

Include operation, status, error code, work task ID, asset ID when available, and sanitized error details. Do not log API keys or raw environment values.

### 12. Keep Repository Git Behavior Existing

Affected files:

- only existing git helpers if the current workflow already commits generated artifacts

Do not add a new asset-specific Git strategy. If existing workflow completion commits artifacts, asset production should follow that pattern. If not, leave Git behavior unchanged and record generated files through manifest/work-task metadata.

## Data Contracts

`AssetManifest` should contain at least:

- `document_type`
- `version`
- `project_id`
- `work_task_id`
- `source_task_id`
- `status`
- `style_reference_path`
- `style_reference_metadata_path`
- `assets`
- `created_at`
- `updated_at`
- `last_error`

Each asset should contain at least:

- `id`
- `name`
- `type`
- `description`
- `purpose`
- `output_path`
- `requirements`
- `reference_required`
- `status`
- `attempts`
- `max_regenerations`
- `latest_candidate_path`
- `approved_path`
- `prompt_result`
- `last_qa_result`
- `approval_source`
- `model_id`
- `created_at`
- `updated_at`

Production-plan task output:

```text
asset-manifest.json
```

Work-task output files may include:

```text
asset-manifest.json
repository/public/assets/items/brass-key.png
repository/public/assets/rooms/dark-library.png
```

Director required-input validation should continue to accept only simple production artifacts. Repository paths should be displayed from trusted manifest/output metadata, not used as production-plan `required_inputs`.

## Error Handling

Controlled failures should map to existing `DirectorErrorCode` values where possible:

- missing visual design/reference/context: `PRECONDITION_FAILED`
- invalid asset manifest: `EXECUTION_ERROR`
- unsupported capability/model/reference-image mode: `CAPABILITY_ERROR` or `EXECUTION_ERROR`
- image generation/provider failures: retryable `EXECUTION_ERROR`
- Graphic QA provider/structured-output failures: retryable `REVIEW_ERROR`
- storage/path failures: `STORAGE_ERROR`
- Director continuation failure after asset completion: non-success result that preserves the completed work task and shows the continuation reason

Retryable provider/reviewer failures should keep the work task active and retryable, matching the current corrected work-task behavior. Deterministic invalid manifest/path/capability errors may fail the work task.

When an asset exhausts QA retries, do not mark the whole workflow completed. Set the asset and work task to `waiting_for_human_review`, keep `active_work_task_id`, and show the candidate plus findings in the UI.

## Tests

Add or update deterministic tests. Do not call live Gemini.

Suggested locations:

- `tests/test_asset_task_creator.py`
- `tests/test_visual_asset_manifest.py`
- `tests/test_asset_production_workflow.py`
- `tests/test_work_task_dispatch.py`
- `tests/test_production_planner_service.py`
- `tests/test_production_plan_models.py`
- `tests/test_director_service.py`
- `tests/test_project_workspace_page.py` if Streamlit UI helpers are already testable

Cover:

- asset task creator accepts required image assets from visual/game context,
- procedural-only visual design produces an empty completed manifest,
- duplicate asset IDs are rejected,
- duplicate output paths are rejected,
- unsafe repository paths and traversal are rejected,
- unsupported asset types are rejected,
- output paths are normalized/controlled by application code,
- manifest persistence survives reread,
- first pending asset is selected deterministically,
- completed assets are skipped,
- only one asset is active at a time,
- approved QA writes the asset to `repository/...` and updates manifest,
- rejected QA regenerates up to the configured limit,
- exhausted retries enter human-review state,
- human approval promotes latest candidate to approved asset,
- human regeneration feedback affects only the current asset,
- image-generation request receives visual-reference bytes when `reference_required` is true,
- unsupported reference input produces a clear error instead of silently ignoring the reference,
- `graphic_prompt_writer`, `image_generator`, and `graphic_qa` are reused through injected fakes,
- production task remains incomplete while assets are pending,
- production task completes only when all required assets are approved or no assets are required,
- `asset_production_workflow` is registered and dispatched,
- future production plans can include/receive asset-production between visual reference and code workflow,
- debug insertion adds a real production task before code generation and blocks code workflow,
- debug insertion rejects projects after code generation has completed,
- repository PNG assets and manifest are included in UI document options,
- messages include stage, model, attempt count, retry/human reason, and completion.

## Validation Commands

Run:

```powershell
.venv\Scripts\python.exe -m pytest --basetemp .pytest-tmp
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
```

## Acceptance Criteria

- `asset_task_creator` and `asset_production_workflow` are present in the capability registry and use only existing real agents/tools plus the new prompt.
- An approved visual reference can be used as immutable style input for individual asset generation.
- `studio/asset-manifest.json` is the persisted source of truth for asset state.
- Manifest validation rejects duplicate IDs, duplicate output paths, unsafe paths, unsupported types, and path traversal.
- Asset generation uses the configured image model from Settings.
- Reference-image input is passed to the provider when required and supported.
- Missing provider/model reference support is reported clearly and is not silently ignored.
- Assets are generated sequentially with initial attempt plus at most two regenerations.
- Graphic QA approves assets or sends them to bounded retry/human review.
- Human fallback can approve or regenerate only the current asset.
- Approved assets are written to safe `repository/...` paths and are openable from the project page.
- Production remains blocked before game generation until asset production completes when the task is inserted into the plan.
- The debug button can insert the missing asset-production task for pre-code-generation test projects without creating fake source task IDs.
- Future production plans can include asset production in the main Director pipeline.
- All new behavior is covered by fake-based tests and validation commands pass.

## Risks And Notes

- The current image provider boundary does not support reference images yet. The Coder must extend it carefully around the installed Google GenAI API and add fakes so default tests remain offline.
- Controlled debug plan augmentation intentionally relaxes the earlier "immutable after approval" rule for development/testing before code generation starts. It must be guarded, versioned, messaged as debug behavior, and rejected once game generation has completed.
- The production plan should use `asset-manifest.json` as the schedulable artifact. Individual repository asset files are implementation outputs recorded inside the manifest and work-task registry.
- If the visual design requests SVG/vector assets, this milestone should either generate approved raster equivalents when appropriate or stop with a clear unsupported-asset message. Do not invent an SVG-generation pipeline inside this task.
