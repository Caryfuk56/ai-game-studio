"""Trusted prompt loading."""

from pathlib import Path

PROMPT_ROOT = Path(__file__).resolve().parents[1] / "prompts"
KNOWN_PROMPTS = {"project_brief_creator.md"}


def load_prompt(prompt_name: str) -> str:
    """Load a known prompt file using UTF-8."""
    if prompt_name not in KNOWN_PROMPTS:
        raise ValueError(f"Unknown prompt '{prompt_name}'.")
    prompt_path = (PROMPT_ROOT / prompt_name).resolve()
    if PROMPT_ROOT.resolve() not in prompt_path.parents:
        raise ValueError(f"Prompt path escaped prompt root: {prompt_name}.")
    return prompt_path.read_text(encoding="utf-8")
