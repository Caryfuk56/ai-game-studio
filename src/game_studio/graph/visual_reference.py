"""Visual-reference graph contracts."""

from typing import Any, TypedDict


class VisualReferenceGraphState(TypedDict, total=False):
    """Serializable state for visual-reference generation."""

    project_id: str
    work_task_id: str
    source_task_id: str
    visual_design_markdown: str
    requirement_decision: dict[str, Any]
    graphic_prompt: dict[str, Any]
    attempt: int
    candidate_path: str
    qa_result: dict[str, Any]
    approved_image_path: str
    status: str
    error: str
    messages: list[dict[str, Any]]


def visual_reference_thread_id(project_id: str, work_task_id: str) -> str:
    """Return a stable LangGraph thread ID for a visual reference run."""
    return f"{project_id}:{work_task_id}:visual-reference"


def build_visual_reference_graph() -> Any:
    """Build the minimal visual-reference graph when LangGraph is installed."""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as error:
        raise RuntimeError("LangGraph is not installed.") from error

    graph = StateGraph(VisualReferenceGraphState)
    graph.add_node("load_context", _passthrough_node)
    graph.add_node("decide_asset_requirement", _passthrough_node)
    graph.add_node("write_graphic_prompt", _passthrough_node)
    graph.add_node("generate_image", _passthrough_node)
    graph.add_node("graphic_qa", _passthrough_node)
    graph.add_node("persist_approved_reference", _passthrough_node)
    graph.add_node("enter_human_fallback", _passthrough_node)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "decide_asset_requirement")
    graph.add_edge("decide_asset_requirement", "write_graphic_prompt")
    graph.add_edge("write_graphic_prompt", "generate_image")
    graph.add_edge("generate_image", "graphic_qa")
    graph.add_edge("graphic_qa", "persist_approved_reference")
    graph.add_edge("persist_approved_reference", END)
    return graph


def _passthrough_node(state: VisualReferenceGraphState) -> VisualReferenceGraphState:
    """Return state unchanged for the explicit MVP graph skeleton."""
    return state
