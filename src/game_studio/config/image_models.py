"""Central Gemini image model option definitions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ImageModelOption:
    """Supported Gemini image model option for selection and validation."""

    model_id: str
    label: str
    description: str


GEMINI_3_1_FLASH_LITE_IMAGE_MODEL_ID = "gemini-3.1-flash-lite-image"
GEMINI_3_1_FLASH_IMAGE_MODEL_ID = "gemini-3.1-flash-image"
GEMINI_3_PRO_IMAGE_MODEL_ID = "gemini-3-pro-image"

DEFAULT_IMAGE_MODEL_ID = GEMINI_3_1_FLASH_LITE_IMAGE_MODEL_ID

SUPPORTED_IMAGE_MODELS: tuple[ImageModelOption, ...] = (
    ImageModelOption(
        model_id=GEMINI_3_1_FLASH_LITE_IMAGE_MODEL_ID,
        label="Gemini 3.1 Flash-Lite Image",
        description="Fastest and lowest-cost current Gemini image model.",
    ),
    ImageModelOption(
        model_id=GEMINI_3_1_FLASH_IMAGE_MODEL_ID,
        label="Gemini 3.1 Flash Image",
        description="General-purpose image model with stronger quality and references.",
    ),
    ImageModelOption(
        model_id=GEMINI_3_PRO_IMAGE_MODEL_ID,
        label="Gemini 3 Pro Image",
        description="Premium image model for highest-quality visual references.",
    ),
)


def get_supported_image_model_ids() -> tuple[str, ...]:
    """Return supported Gemini image model identifiers."""
    return tuple(option.model_id for option in SUPPORTED_IMAGE_MODELS)


def validate_image_model_id(model_id: str) -> str:
    """Return a supported image model id or raise ValueError."""
    if model_id not in get_supported_image_model_ids():
        supported = ", ".join(get_supported_image_model_ids())
        raise ValueError(
            f"Unsupported Gemini image model '{model_id}'. Supported: {supported}."
        )
    return model_id
