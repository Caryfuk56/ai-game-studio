"""Deterministic validation for generated production plans."""

from game_studio.domain.capabilities import CapabilityRegistry
from game_studio.domain.production_plan import ProductionPlan, ProductionTask

INITIAL_PROJECT_ARTIFACTS = frozenset(
    {
        "project-brief.md",
        "production-plan.json",
    }
)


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
    _validate_no_task_dependency_cycles(plan)
    _validate_required_inputs(
        plan,
        initial_artifacts or set(INITIAL_PROJECT_ARTIFACTS),
    )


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
            _validate_task_inputs(task, reachable_outputs)
            reachable_outputs.update(task.outputs)
            completed.add(task.id)
            pending.pop(task.id)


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
        raise ProductionPlanValidationError(
            f"Task {task.id} references unavailable required inputs: "
            f"{', '.join(missing)}."
        )
