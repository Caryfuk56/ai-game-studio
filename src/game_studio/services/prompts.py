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
    "planning/project_plan_reviewer.md",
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
