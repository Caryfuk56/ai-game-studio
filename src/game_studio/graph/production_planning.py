"""Production-planning graph contracts.

The application service owns dependency injection and persistence. This module
keeps the first graph state explicit and import-light for tests.
"""

from typing import Any, TypedDict


class ProductionPlanningGraphState(TypedDict, total=False):
    """Serializable state for the production-planning workflow."""

    project_id: str
    project_path: str
    brief_markdown: str
    capability_registry: dict[str, Any]
    production_plan: dict[str, Any]
    review_result: dict[str, Any]
    review_iteration_count: int
    max_review_iterations: int
    human_approved: bool
    status: str
    messages: list[dict[str, Any]]
    error: str


def production_planning_thread_id(project_id: str) -> str:
    """Return the stable LangGraph thread ID for a project planning run."""
    return f"{project_id}:production-planning"


def build_production_planning_graph() -> Any:
    """Build the minimal production-planning graph when LangGraph is installed."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as error:
        raise RuntimeError("LangGraph is not installed.") from error

    graph = StateGraph(ProductionPlanningGraphState)
    graph.add_node("validate_preconditions", _passthrough_node)
    graph.add_node("load_inputs", _passthrough_node)
    graph.add_node("project_planner", _passthrough_node)
    graph.add_node("project_plan_reviewer", _passthrough_node)
    graph.add_node("persist_draft_plan", _passthrough_node)
    graph.add_node("wait_for_human_approval", _passthrough_node)
    graph.add_node("update_approval_state", _passthrough_node)
    graph.add_node("update_diary", _passthrough_node)
    graph.add_node("git_commit", _passthrough_node)
    graph.add_edge(START, "validate_preconditions")
    graph.add_edge("validate_preconditions", "load_inputs")
    graph.add_edge("load_inputs", "project_planner")
    graph.add_edge("project_planner", "project_plan_reviewer")
    graph.add_edge("project_plan_reviewer", "persist_draft_plan")
    graph.add_edge("persist_draft_plan", "wait_for_human_approval")
    graph.add_edge("wait_for_human_approval", "update_approval_state")
    graph.add_edge("update_approval_state", "update_diary")
    graph.add_edge("update_diary", "git_commit")
    graph.add_edge("git_commit", END)
    return graph


def _passthrough_node(
    state: ProductionPlanningGraphState,
) -> ProductionPlanningGraphState:
    """Return state unchanged for the explicit MVP graph skeleton."""
    return state
