"""Central Gemini model option definitions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GeminiModelOption:
    """Supported Gemini model option for selection and validation."""

    model_id: str
    label: str
    description: str


GEMINI_3_1_PRO_PREVIEW_MODEL_ID = "gemini-3.1-pro-preview"
GEMINI_3_6_FLASH_MODEL_ID = "gemini-3.6-flash"
GEMINI_3_5_FLASH_MODEL_ID = "gemini-3.5-flash"
GEMINI_3_5_FLASH_LITE_MODEL_ID = "gemini-3.5-flash-lite"

SUPPORTED_GEMINI_MODELS: tuple[GeminiModelOption, ...] = (
    GeminiModelOption(
        model_id=GEMINI_3_6_FLASH_MODEL_ID,
        label="Gemini 3.6 Flash",
        description="Fast flagship model for coding, agents and general tasks.",
    ),
    GeminiModelOption(
        model_id=GEMINI_3_5_FLASH_MODEL_ID,
        label="Gemini 3.5 Flash",
        description="Balanced performance and cost for everyday workloads.",
    ),
    GeminiModelOption(
        model_id=GEMINI_3_5_FLASH_LITE_MODEL_ID,
        label="Gemini 3.5 Flash-Lite",
        description="Lowest-cost, low-latency model for simple or high-volume tasks.",
    ),
    GeminiModelOption(
        model_id=GEMINI_3_1_PRO_PREVIEW_MODEL_ID,
        label="Gemini 3.1 Pro Preview",
        description="Preview Pro reasoning model for complex analysis and coding.",
    ),
)


def get_supported_model_ids() -> tuple[str, ...]:
    """Return supported Gemini model identifiers."""
    return tuple(option.model_id for option in SUPPORTED_GEMINI_MODELS)
