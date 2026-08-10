"""Trusted prompt and prompt-adjacent asset loading."""

import json
from pathlib import Path
from typing import Any

PROMPT_ROOT = Path(__file__).resolve().parents[1] / "prompts"
KNOWN_PROMPTS = {
    "context_summarizer.md",
    "project_brief_creator.md",
    "production_planner.md",
    "task_writer.md",
    "graphic_prompt_writer.md",
    "graphic_qa.md",
    "asset_task_creator.md",
    "planning/project_plan_reviewer.md",
    "visual_asset_requirement.md",
    "work_task_reviewer.md",
}
KNOWN_JSON_ASSETS = {"agents_tools_definition.json"}


def load_prompt(prompt_name: str) -> str:
    """Load a known prompt file using UTF-8."""
    if prompt_name not in KNOWN_PROMPTS:
        raise ValueError(f"Unknown prompt '{prompt_name}'.")
    prompt_path = (PROMPT_ROOT / prompt_name).resolve()
    if PROMPT_ROOT.resolve() not in prompt_path.parents:
        raise ValueError(f"Prompt path escaped prompt root: {prompt_name}.")
    return prompt_path.read_text(encoding="utf-8")


def load_capability_prompt(relative_path: str) -> str:
    """Load capability instructions from a safe registry relative path."""
    if relative_path in {"", ".", ".."}:
        raise ValueError("Capability prompt path is invalid.")
    prompt_path = (PROMPT_ROOT / relative_path).resolve()
    prompt_root = PROMPT_ROOT.resolve()
    if prompt_root not in prompt_path.parents:
        raise ValueError(
            f"Capability prompt path escaped prompt root: {relative_path}."
        )
    if not prompt_path.is_file():
        raise FileNotFoundError(f"Capability prompt is missing: {relative_path}.")
    return prompt_path.read_text(encoding="utf-8")


def load_prompt_json(asset_name: str) -> dict[str, Any]:
    """Load a known JSON asset from the prompt directory."""
    if asset_name not in KNOWN_JSON_ASSETS:
        raise ValueError(f"Unknown prompt JSON asset '{asset_name}'.")
    asset_path = (PROMPT_ROOT / asset_name).resolve()
    if PROMPT_ROOT.resolve() not in asset_path.parents:
        raise ValueError(f"Prompt asset path escaped prompt root: {asset_name}.")
    content = asset_path.read_text(encoding="utf-8")
    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise ValueError(f"Prompt JSON asset must be an object: {asset_name}.")
    return payload
