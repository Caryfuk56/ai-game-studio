"""Initial deterministic code workflow for test-game continuation."""

import re
from html import escape

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.director import (
    DirectorErrorCode,
    WorkTaskExecutionResult,
)
from game_studio.domain.llm import LlmModelSelection
from game_studio.services import messenger
from game_studio.services.project_storage import (
    ProjectStorageError,
    project_binary_exists,
    project_document_exists,
    read_project_document,
    write_project_document,
    write_repository_file,
)
from game_studio.services.workflow_task_runtime import (
    DirectorRunnerCallable,
    WorkflowTaskRuntime,
    WorkflowTaskRuntimeError,
    complete_workflow_task,
    fail_workflow_task,
    load_active_workflow_task,
    mark_workflow_task_in_progress,
)


class CodeWorkflowError(RuntimeError):
    """Raised when deterministic code workflow cannot complete."""


def start_code_workflow(
    project_id: str,
    work_task_id: str,
    *,
    model_selection: LlmModelSelection | None = None,
    capability_registry: CapabilityRegistry | None = None,
    director_runner: DirectorRunnerCallable | None = None,
) -> WorkTaskExecutionResult:
    """Create a small trusted playable test-game scaffold."""
    runtime: WorkflowTaskRuntime | None = None
    try:
        runtime = load_active_workflow_task(
            project_id,
            work_task_id,
            "code_workflow",
            capability_registry=capability_registry,
        )
        runtime = mark_workflow_task_in_progress(runtime)
        _validate_required_inputs(runtime)
        context = _collect_code_context(runtime)
        _write_repository_scaffold(runtime, context)
        write_project_document(
            runtime.project,
            "studio/playable-game-build.md",
            _render_build_summary(runtime, context),
        )
        messages = [
            messenger.progress(f"Starting code_workflow for {runtime.work_task.id}."),
            messenger.success(
                "Created repository/index.html, repository/style.css, "
                "repository/game.js and playable-game-build.md."
            ),
        ]
        return complete_workflow_task(
            runtime,
            output_files=[
                "playable-game-build.md",
                "repository/index.html",
                "repository/style.css",
                "repository/game.js",
                "repository/README.md",
            ],
            messages=messages,
            model_selection=model_selection,
            director_runner=director_runner,
            diary_entry=(
                f"- {runtime.work_task.id} created deterministic test-game files."
            ),
        )
    except (ProjectStorageError, WorkflowTaskRuntimeError, CodeWorkflowError) as error:
        return fail_workflow_task(
            runtime,
            text=_safe_error_text(error),
            error_code=DirectorErrorCode.CAPABILITY_ERROR,
            operation="start_code_workflow",
            retryable=False,
        )


def _validate_required_inputs(runtime: WorkflowTaskRuntime) -> None:
    for artifact_name in runtime.work_task.required_inputs:
        if not _required_input_exists(runtime, artifact_name):
            raise CodeWorkflowError(f"Required input is missing: {artifact_name}.")


def _required_input_exists(
    runtime: WorkflowTaskRuntime,
    artifact_name: str,
) -> bool:
    if artifact_name == "project-brief.md":
        return project_document_exists(
            runtime.project,
            runtime.project.project_brief.path,
        )
    if artifact_name == "production-plan.json":
        return project_document_exists(
            runtime.project,
            runtime.project.document_paths.production_plan,
        )
    _validate_artifact_name(artifact_name)
    path = f"studio/{artifact_name}"
    if _is_binary_artifact(artifact_name):
        return project_binary_exists(runtime.project, path)
    return project_document_exists(runtime.project, path)


def _validate_artifact_name(artifact_name: str) -> None:
    if artifact_name in {"", ".", ".."}:
        raise CodeWorkflowError("Required input artifact name is invalid.")
    if "/" in artifact_name or "\\" in artifact_name:
        raise CodeWorkflowError(
            "Required input artifact names must not contain path separators."
        )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", artifact_name):
        raise CodeWorkflowError(
            "Required input artifact name contains unsupported characters."
        )


def _is_binary_artifact(artifact_name: str) -> bool:
    return artifact_name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))


def _collect_code_context(runtime: WorkflowTaskRuntime) -> dict[str, str]:
    context = {
        "title": runtime.project.title,
        "brief": _read_optional(runtime, runtime.project.project_brief.path),
        "game_design": _read_optional(runtime, "studio/game-design.md"),
        "technical_design": _read_optional(runtime, "studio/technical-design.md"),
        "visual_design": _read_optional(runtime, "studio/visual-design.md"),
        "implementation_tasks": _read_optional(
            runtime,
            "studio/implementation-tasks.json",
        ),
        "visual_reference": "not available",
    }
    if project_binary_exists(runtime.project, "studio/visual-reference.png"):
        context["visual_reference"] = "studio/visual-reference.png"
    return context


def _read_optional(runtime: WorkflowTaskRuntime, path: str) -> str:
    if not project_document_exists(runtime.project, path):
        return ""
    return read_project_document(runtime.project, path)


def _write_repository_scaffold(
    runtime: WorkflowTaskRuntime,
    context: dict[str, str],
) -> None:
    write_repository_file(
        runtime.project, "README.md", _render_repository_readme(runtime)
    )
    write_repository_file(runtime.project, "index.html", _render_index_html(context))
    write_repository_file(runtime.project, "style.css", _render_style_css())
    write_repository_file(runtime.project, "game.js", _render_game_js(context))


def _render_repository_readme(runtime: WorkflowTaskRuntime) -> str:
    return (
        f"# {runtime.project.title}\n\n"
        "This is a deterministic test-game scaffold generated by Agent Game Studio.\n"
        "Open `index.html` in a browser to try the current build.\n"
    )


def _render_index_html(context: dict[str, str]) -> str:
    title = escape(context["title"])
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <main class="game-shell">
    <h1>{title}</h1>
    <canvas id="game" width="800" height="600" aria-label="Playable test game"></canvas>
    <p id="status">Collect moon fruit, avoid drifting shadows, and reach 5 points.</p>
  </main>
  <script src="game.js"></script>
</body>
</html>
"""


def _render_style_css() -> str:
    return """html, body {
  margin: 0;
  min-height: 100%;
  background: #111827;
  color: #f9fafb;
  font-family: Arial, sans-serif;
}

.game-shell {
  display: grid;
  min-height: 100vh;
  place-items: center;
  gap: 12px;
}

canvas {
  background: #0f172a;
  border: 2px solid #e5e7eb;
}
"""


def _render_game_js(context: dict[str, str]) -> str:
    title = escape(context["title"])
    return f"""const canvas = document.getElementById("game");
const ctx = canvas.getContext("2d");
const status = document.getElementById("status");

const player = {{ x: 380, y: 280, size: 28, speed: 6 }};
const fruit = {{ x: 120, y: 120, size: 18 }};
let score = 0;
const keys = new Set();

window.addEventListener("keydown", event => keys.add(event.key));
window.addEventListener("keyup", event => keys.delete(event.key));

function movePlayer() {{
  if (keys.has("ArrowLeft")) player.x -= player.speed;
  if (keys.has("ArrowRight")) player.x += player.speed;
  if (keys.has("ArrowUp")) player.y -= player.speed;
  if (keys.has("ArrowDown")) player.y += player.speed;
  player.x = Math.max(0, Math.min(canvas.width - player.size, player.x));
  player.y = Math.max(0, Math.min(canvas.height - player.size, player.y));
}}

function overlaps(a, b) {{
  return a.x < b.x + b.size && a.x + a.size > b.x &&
    a.y < b.y + b.size && a.y + a.size > b.y;
}}

function relocateFruit() {{
  fruit.x = Math.floor(Math.random() * (canvas.width - fruit.size));
  fruit.y = Math.floor(Math.random() * (canvas.height - fruit.size));
}}

function draw() {{
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#38bdf8";
  ctx.fillRect(player.x, player.y, player.size, player.size);
  ctx.fillStyle = "#facc15";
  ctx.beginPath();
  ctx.arc(fruit.x, fruit.y, fruit.size, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#f9fafb";
  ctx.font = "20px Arial";
  ctx.fillText("{title} score: " + score, 20, 32);
}}

function loop() {{
  movePlayer();
  if (overlaps(player, fruit)) {{
    score += 1;
    relocateFruit();
    status.textContent = score >= 5 ? "Test goal reached." : "Score: " + score;
  }}
  draw();
  requestAnimationFrame(loop);
}}

loop();
"""


def _render_build_summary(
    runtime: WorkflowTaskRuntime,
    context: dict[str, str],
) -> str:
    visual_reference_line = (
        f"- Visual reference: `{context['visual_reference']}`\n"
        if context["visual_reference"] != "not available"
        else "- Visual reference: not available or not required\n"
    )
    return (
        "# Playable Game Build\n\n"
        "Generated deterministic test-game scaffold for "
        f"**{runtime.project.title}**.\n\n"
        "## Repository files\n\n"
        "- `repository/index.html`\n"
        "- `repository/style.css`\n"
        "- `repository/game.js`\n"
        "- `repository/README.md`\n\n"
        "## Context\n\n"
        f"{visual_reference_line}"
        "- Build type: deterministic local test scaffold\n"
    )


def _safe_error_text(error: Exception) -> str:
    text = str(error) or error.__class__.__name__
    return text[:1000]
