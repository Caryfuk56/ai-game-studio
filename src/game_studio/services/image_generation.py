"""Gemini image generation provider boundary."""

import base64
from typing import Any, Protocol

from game_studio.config.llm import get_google_api_key
from game_studio.domain.visual_reference import (
    ImageGenerationRequest,
    ImageGenerationResult,
)


class ImageGenerationProvider(Protocol):
    """Provider protocol for tests and live Gemini image generation."""

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        """Generate one image."""


class ImageGenerationError(RuntimeError):
    """Raised when image generation fails."""


class GeminiImageGenerationProvider:
    """Google Gemini image-generation provider."""

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        """Generate one image through the Gemini API."""
        api_key = get_google_api_key()
        if api_key is None:
            raise ImageGenerationError("GOOGLE_API_KEY is not configured.")
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            response = client.interactions.create(
                model=request.model_id,
                input=_build_input(request),
                response_format={
                    "image_config": {
                        "aspect_ratio": request.aspect_ratio,
                        "image_size": request.image_size,
                    }
                },
            )
            image_bytes, mime_type = _extract_image(response)
            return ImageGenerationResult(
                image_bytes=image_bytes,
                mime_type=mime_type,
                model_id=request.model_id,
                provider="gemini",
            )
        except ImageGenerationError:
            raise
        except Exception as error:
            raise ImageGenerationError(_provider_error_text(error)) from error


def generate_image(
    request: ImageGenerationRequest,
    *,
    provider: ImageGenerationProvider | None = None,
) -> ImageGenerationResult:
    """Generate an image through the configured provider."""
    return (provider or GeminiImageGenerationProvider()).generate(request)


def _build_prompt(request: ImageGenerationRequest) -> str:
    if request.negative_prompt:
        return (f"{request.prompt}\n\nAvoid: {request.negative_prompt.strip()}").strip()
    return request.prompt


def _build_input(request: ImageGenerationRequest) -> Any:
    prompt = _build_prompt(request)
    if request.reference_image_bytes is None:
        if request.reference_required:
            raise ImageGenerationError(
                "Image generation requires a visual reference, but no reference "
                "image was provided."
            )
        return prompt
    return [
        {"type": "text", "text": prompt},
        {
            "type": "image",
            "data": base64.b64encode(request.reference_image_bytes).decode("utf-8"),
            "mime_type": request.reference_image_mime_type or "image/png",
        },
    ]


def _extract_image(response: Any) -> tuple[bytes, str]:
    candidates = []
    output_image = getattr(response, "output_image", None)
    if output_image is not None:
        candidates.append(output_image)
    outputs = getattr(response, "outputs", None)
    if outputs:
        candidates.extend(outputs)
    if isinstance(response, dict):
        if response.get("output_image") is not None:
            candidates.append(response["output_image"])
        candidates.extend(response.get("outputs", []) or [])

    for candidate in candidates:
        data = _candidate_value(candidate, "data")
        if data is None:
            data = _candidate_value(candidate, "image_bytes")
        if data is None:
            continue
        mime_type = _candidate_value(candidate, "mime_type") or "image/png"
        if isinstance(data, bytes):
            return data, str(mime_type)
        if isinstance(data, str):
            return base64.b64decode(data), str(mime_type)
    raise ImageGenerationError("Gemini image response did not contain image data.")


def _candidate_value(candidate: Any, key: str) -> Any:
    if isinstance(candidate, dict):
        return candidate.get(key)
    return getattr(candidate, key, None)


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Gemini image model is unavailable. Choose a supported image model."
    if "DEADLINE_EXCEEDED" in text or "deadline" in text.lower():
        return f"Gemini image generation timed out. {_sanitize(error)}"
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Gemini image generation failed: {_sanitize(error)}"


def _sanitize(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
