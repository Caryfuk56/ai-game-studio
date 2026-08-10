"""Deterministic validation for generated production plans."""

import re

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.production_plan import (
    ProductionPlan,
    ProductionTask,
    ProductionTaskStatus,
)

INITIAL_PROJECT_ARTIFACTS = frozenset(
    {
        "project-brief.md",
        "production-plan.json",
    }
)
VISUAL_REFERENCE_ARTIFACTS = frozenset(
    {
        "visual-reference.png",
        "visual-reference.json",
    }
)
ASSET_MANIFEST_ARTIFACT = "asset-manifest.json"


class ProductionPlanValidationError(ValueError):
    """Raised when a generated production plan is not executable."""


def validate_generated_production_plan(
    plan: ProductionPlan,
    capability_registry: CapabilityRegistry,
    initial_artifacts: set[str] | None = None,
) -> None:
    """Validate generated plan references deterministically."""
    try:
        plan.ensure_capabilities_available(capability_registry.available_names())
    except ValueError as error:
        raise ProductionPlanValidationError(str(error)) from error
    _validate_task_dependency_links(plan)
    _validate_no_task_dependency_cycles(plan)
    _validate_required_inputs(
        plan,
        initial_artifacts or set(INITIAL_PROJECT_ARTIFACTS),
    )


def add_visual_reference_workflow_task(
    plan: ProductionPlan,
    capability_registry: CapabilityRegistry,
) -> ProductionPlan:
    """Return a plan with a visual-reference workflow after visual design."""
    if "visual_reference_workflow" not in capability_registry.available_names():
        return plan
    if _has_visual_reference_task(plan):
        return plan
    visual_design_task = _find_visual_design_task(plan)
    if visual_design_task is None:
        return plan

    new_task_id = _next_task_id(plan)
    visual_reference_consumers = _visual_reference_consumer_ids(plan)
    inserted_task = ProductionTask(
        id=new_task_id,
        name="Create visual reference",
        description=(
            "Run the visual reference workflow after visual design to decide "
            "whether generated image guidance is required and produce it when needed."
        ),
        recommended_capabilities=["visual_reference_workflow"],
        required_inputs=_visual_reference_required_inputs(plan, visual_design_task),
        outputs=["visual-reference.png", "visual-reference.json"],
        acceptance_criteria=[
            "The visual reference workflow completes or records that no generated "
            "reference is required.",
            "If generated image guidance is required, visual-reference.png and "
            "visual-reference.json are persisted.",
        ],
        blocked_by=[visual_design_task.id],
        blocks=visual_reference_consumers,
        milestone=visual_design_task.milestone,
        status=ProductionTaskStatus.PENDING,
    )

    tasks = []
    inserted = False
    for task in plan.tasks:
        if task.id == visual_design_task.id:
            task = _add_unique_blocks(task, [new_task_id])
        if task.id in visual_reference_consumers:
            task = _add_unique_blocked_by(task, [new_task_id])
        tasks.append(task)
        if task.id == visual_design_task.id:
            tasks.append(inserted_task)
            inserted = True
    if not inserted:
        tasks.append(inserted_task)
    augmented = plan.model_copy(update={"tasks": tasks})
    validate_generated_production_plan(augmented, capability_registry)
    return augmented


def add_asset_production_workflow_task(
    plan: ProductionPlan,
    capability_registry: CapabilityRegistry,
) -> ProductionPlan:
    """Return a plan with asset production between visual reference and code."""
    if "asset_production_workflow" not in capability_registry.available_names():
        return plan
    if _has_asset_production_task(plan):
        return plan
    visual_reference_task = _find_visual_reference_task(plan)
    if visual_reference_task is None:
        return plan
    code_consumers = _code_workflow_consumer_ids(plan)
    if not code_consumers:
        return plan

    new_task_id = _next_task_id(plan)
    inserted_task = ProductionTask(
        id=new_task_id,
        name="Produce visual assets",
        description=(
            "Create a validated manifest of individual generated raster assets "
            "and produce approved assets before game implementation starts."
        ),
        recommended_capabilities=["asset_production_workflow"],
        required_inputs=_asset_production_required_inputs(plan, visual_reference_task),
        outputs=[ASSET_MANIFEST_ARTIFACT],
        acceptance_criteria=[
            "asset-manifest.json records required generated image assets.",
            "Required assets are approved or the manifest records that no generated "
            "image assets are needed.",
        ],
        blocked_by=[visual_reference_task.id],
        blocks=code_consumers,
        milestone=visual_reference_task.milestone,
        status=ProductionTaskStatus.PENDING,
    )

    tasks = []
    inserted = False
    for task in plan.tasks:
        if task.id == visual_reference_task.id:
            task = _add_unique_blocks(task, [new_task_id])
        if task.id in code_consumers:
            task = _add_unique_blocked_by(task, [new_task_id])
            task = _add_unique_required_inputs(task, [ASSET_MANIFEST_ARTIFACT])
        tasks.append(task)
        if task.id == visual_reference_task.id:
            tasks.append(inserted_task)
            inserted = True
    if not inserted:
        tasks.append(inserted_task)
    augmented = plan.model_copy(update={"tasks": tasks})
    validate_generated_production_plan(augmented, capability_registry)
    return augmented


def _validate_no_task_dependency_cycles(plan: ProductionPlan) -> None:
    task_by_id = {task.id: task for task in plan.tasks}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_id: str) -> None:
        if task_id in visited:
            return
        if task_id in visiting:
            raise ProductionPlanValidationError("Task dependencies contain a cycle.")
        visiting.add(task_id)
        for dependency_id in task_by_id[task_id].blocked_by:
            visit(dependency_id)
        visiting.remove(task_id)
        visited.add(task_id)

    for task in plan.tasks:
        visit(task.id)


def _validate_task_dependency_links(plan: ProductionPlan) -> None:
    task_by_id = {task.id: task for task in plan.tasks}
    for task in plan.tasks:
        unknown_blocked_by = set(task.blocked_by) - set(task_by_id)
        unknown_blocks = set(task.blocks) - set(task_by_id)
        if unknown_blocked_by or unknown_blocks:
            raise ProductionPlanValidationError(
                "Task dependency references must exist."
            )
        for dependency_id in task.blocked_by:
            if task.id not in task_by_id[dependency_id].blocks:
                raise ProductionPlanValidationError(
                    "Task dependency links must be symmetrical."
                )
        for blocked_id in task.blocks:
            if task.id not in task_by_id[blocked_id].blocked_by:
                raise ProductionPlanValidationError(
                    "Task dependency links must be symmetrical."
                )


def _validate_required_inputs(
    plan: ProductionPlan,
    initial_artifacts: set[str],
) -> None:
    reachable_outputs = set(initial_artifacts)
    completed: set[str] = set()
    pending = {task.id: task for task in plan.tasks}

    while pending:
        ready_tasks = [
            task
            for task in pending.values()
            if set(task.blocked_by).issubset(completed)
        ]
        if not ready_tasks:
            raise ProductionPlanValidationError(
                "Task dependencies do not contain a reachable execution order."
            )

        ready_tasks.sort(key=lambda task: task.id)
        for task in ready_tasks:
            _validate_task_artifact_names(task)
            _validate_task_inputs(task, reachable_outputs)
            reachable_outputs.update(task.outputs)
            completed.add(task.id)
            pending.pop(task.id)


def _validate_task_artifact_names(task: ProductionTask) -> None:
    for field_name, artifact_names in (
        ("required input", task.required_inputs),
        ("output", task.outputs),
    ):
        invalid = [
            artifact_name
            for artifact_name in artifact_names
            if not _is_supported_artifact_name(artifact_name)
        ]
        if invalid:
            raise ProductionPlanValidationError(
                f"Task {task.id} '{task.name}' uses unsupported {field_name} "
                f"artifact names: {', '.join(invalid)}. Use concrete project "
                "artifact filenames such as project-brief.md, game-design.md, "
                "technical-design.md, implementation-tasks.json, "
                "playable-game-build.md, qa-results.json, or qa-report.md. "
                "Do not use vague resources such as project repository, previous "
                "work, playable game build, or implementation tasks."
            )


def _validate_task_inputs(
    task: ProductionTask,
    reachable_outputs: set[str],
) -> None:
    missing = sorted(
        required_input
        for required_input in task.required_inputs
        if required_input not in reachable_outputs
    )
    if missing:
        available = ", ".join(sorted(reachable_outputs))
        raise ProductionPlanValidationError(
            f"Task {task.id} '{task.name}' references unavailable required inputs: "
            f"{', '.join(missing)}. Available artifacts at this point: "
            f"{available}. Required inputs must be initial project artifacts or "
            "outputs from earlier reachable tasks."
        )


def _is_supported_artifact_name(artifact_name: str) -> bool:
    if artifact_name in {"", ".", ".."}:
        return False
    if "/" in artifact_name or "\\" in artifact_name:
        return False
    return re.fullmatch(r"[A-Za-z0-9_.-]+", artifact_name) is not None


def _has_visual_reference_task(plan: ProductionPlan) -> bool:
    return any(
        "visual-reference.png" in task.outputs
        or "visual_reference_workflow" in task.recommended_capabilities
        for task in plan.tasks
    )


def _has_asset_production_task(plan: ProductionPlan) -> bool:
    return any(
        ASSET_MANIFEST_ARTIFACT in task.outputs
        or "asset_production_workflow" in task.recommended_capabilities
        for task in plan.tasks
    )


def _find_visual_reference_task(plan: ProductionPlan) -> ProductionTask | None:
    for task in plan.tasks:
        if "visual_reference_workflow" in task.recommended_capabilities or any(
            artifact in VISUAL_REFERENCE_ARTIFACTS for artifact in task.outputs
        ):
            return task
    return None


def _code_workflow_consumer_ids(plan: ProductionPlan) -> list[str]:
    return [
        task.id
        for task in plan.tasks
        if "code_workflow" in task.recommended_capabilities
        and ASSET_MANIFEST_ARTIFACT not in task.required_inputs
    ]


def _visual_reference_consumer_ids(plan: ProductionPlan) -> list[str]:
    return [
        task.id
        for task in plan.tasks
        if any(
            artifact in VISUAL_REFERENCE_ARTIFACTS for artifact in task.required_inputs
        )
    ]


def _find_visual_design_task(plan: ProductionPlan) -> ProductionTask | None:
    for task in plan.tasks:
        if (
            "visual-design.md" in task.outputs
            and "art_director" in task.recommended_capabilities
        ):
            return task
    for task in plan.tasks:
        if "visual-design.md" in task.outputs:
            return task
    return None


def _next_task_id(plan: ProductionPlan) -> str:
    highest = 0
    for task in plan.tasks:
        match = re.fullmatch(r"T([0-9]{2})", task.id)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"T{highest + 1:02d}"


def _visual_reference_required_inputs(
    plan: ProductionPlan,
    visual_design_task: ProductionTask,
) -> list[str]:
    required = ["project-brief.md"]
    if _artifact_is_available_before_task(plan, "game-design.md", visual_design_task):
        required.append("game-design.md")
    required.append("visual-design.md")
    return required


def _asset_production_required_inputs(
    plan: ProductionPlan,
    visual_reference_task: ProductionTask,
) -> list[str]:
    required = ["project-brief.md"]
    for artifact_name in (
        "game-design.md",
        "visual-design.md",
    ):
        if (
            artifact_name in visual_reference_task.outputs
            or _artifact_is_available_before_task(
                plan,
                artifact_name,
                visual_reference_task,
            )
        ):
            required.append(artifact_name)
    return required


def _artifact_is_available_before_task(
    plan: ProductionPlan,
    artifact_name: str,
    target_task: ProductionTask,
) -> bool:
    if artifact_name in INITIAL_PROJECT_ARTIFACTS:
        return True
    return any(
        artifact_name in task.outputs
        and (
            artifact_name in target_task.required_inputs
            or task.id in target_task.blocked_by
            or _task_reaches(task.id, target_task.id, plan)
        )
        for task in plan.tasks
    )


def _task_reaches(
    source_task_id: str, target_task_id: str, plan: ProductionPlan
) -> bool:
    task_by_id = {task.id: task for task in plan.tasks}
    visited: set[str] = set()
    stack = [source_task_id]
    while stack:
        task_id = stack.pop()
        if task_id == target_task_id:
            return True
        if task_id in visited:
            continue
        visited.add(task_id)
        stack.extend(task_by_id[task_id].blocks)
    return False


def _add_unique_blocks(task: ProductionTask, blocks: list[str]) -> ProductionTask:
    merged = [*task.blocks]
    for block in blocks:
        if block not in merged:
            merged.append(block)
    return task.model_copy(update={"blocks": merged})


def _add_unique_blocked_by(
    task: ProductionTask, blocked_by: list[str]
) -> ProductionTask:
    merged = [*task.blocked_by]
    for dependency in blocked_by:
        if dependency not in merged:
            merged.append(dependency)
    return task.model_copy(update={"blocked_by": merged})


def _add_unique_required_inputs(
    task: ProductionTask,
    required_inputs: list[str],
) -> ProductionTask:
    merged = [*task.required_inputs]
    for artifact_name in required_inputs:
        if artifact_name not in merged:
            merged.append(artifact_name)
    return task.model_copy(update={"required_inputs": merged})
