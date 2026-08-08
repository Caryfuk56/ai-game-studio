"""Gemini LLM service boundary."""

from collections.abc import Callable
from typing import Any, Protocol

from game_studio.config.llm import get_google_api_key, resolve_model_name
from game_studio.domain.llm import (
    ConnectionStatus,
    LlmConnectionResult,
    LlmModelSelection,
    LlmProvider,
    ModelProfile,
)

CONNECTION_TEST_PROMPT = "Reply with OK."
CONNECTION_TIMEOUT_SECONDS = 20
CONNECTION_MAX_RETRIES = 1
GENERATION_TIMEOUT_SECONDS = 120
GENERATION_MAX_RETRIES = 2


class InvokableModel(Protocol):
    """Minimal protocol needed for a connection check."""

    def invoke(self, input: Any) -> Any:
        """Invoke the model."""


ModelFactory = Callable[[str, str], InvokableModel]


def get_model(
    profile: ModelProfile,
    selection: LlmModelSelection | None = None,
) -> InvokableModel:
    """Create a Gemini chat model for a logical profile."""
    api_key = get_google_api_key()
    if api_key is None:
        raise RuntimeError("GOOGLE_API_KEY is not configured.")

    model_name = resolve_model_name(profile, selection)
    return _create_gemini_model(
        model_name,
        api_key,
        timeout_seconds=GENERATION_TIMEOUT_SECONDS,
        max_retries=GENERATION_MAX_RETRIES,
    )


def test_connection(
    profile: ModelProfile = ModelProfile.CHEAP,
    selection: LlmModelSelection | None = None,
    model_factory: ModelFactory | None = None,
) -> LlmConnectionResult:
    """Run a bounded Gemini connectivity check."""
    model_name = resolve_model_name(profile, selection)
    api_key = get_google_api_key()
    if api_key is None:
        return _result(
            status=ConnectionStatus.MISSING_API_KEY,
            profile=profile,
            model=model_name,
            message="GOOGLE_API_KEY is not configured.",
        )

    factory = model_factory or _create_gemini_model
    try:
        model = (
            factory(model_name, api_key)
            if model_factory
            else _create_gemini_model(
                model_name,
                api_key,
                timeout_seconds=CONNECTION_TIMEOUT_SECONDS,
                max_retries=CONNECTION_MAX_RETRIES,
            )
        )
        model.invoke(CONNECTION_TEST_PROMPT)
    except Exception as error:  # Provider boundary: translate to app-level result.
        status = _classify_provider_error(error)
        return _result(
            status=status,
            profile=profile,
            model=model_name,
            message=_message_for_status(status),
        )

    return _result(
        status=ConnectionStatus.SUCCESS,
        profile=profile,
        model=model_name,
        message="Gemini connection succeeded.",
    )


def _create_gemini_model(
    model_name: str,
    api_key: str,
    *,
    timeout_seconds: int,
    max_retries: int,
) -> InvokableModel:
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=model_name,
        api_key=api_key,
        max_retries=max_retries,
        timeout=timeout_seconds,
    )


def _result(
    *,
    status: ConnectionStatus,
    profile: ModelProfile,
    model: str,
    message: str,
) -> LlmConnectionResult:
    return LlmConnectionResult(
        success=status is ConnectionStatus.SUCCESS,
        status=status,
        message=message,
        provider=LlmProvider.GEMINI,
        profile=profile,
        model=model,
    )


def _classify_provider_error(error: Exception) -> ConnectionStatus:
    code = _get_error_code(error)
    status_name = _get_status_name(error).upper()
    class_name = error.__class__.__name__.lower()
    message = str(error).lower()

    if code in {401, 403} or "permission_denied" in status_name:
        return ConnectionStatus.AUTHENTICATION_ERROR
    if code == 404 or "not_found" in status_name or "not found" in message:
        return ConnectionStatus.MODEL_UNAVAILABLE
    if code == 429 or "resource_exhausted" in status_name:
        return ConnectionStatus.RATE_LIMITED
    if (
        code in {408, 500, 502, 503, 504}
        or "unavailable" in status_name
        or "deadline" in status_name
        or "timeout" in class_name
        or "retry" in class_name
    ):
        return ConnectionStatus.TEMPORARY_ERROR
    return ConnectionStatus.UNKNOWN_ERROR


def _get_error_code(error: Exception) -> int | None:
    code = getattr(error, "code", None)
    if isinstance(code, int):
        return code
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    return None


def _get_status_name(error: Exception) -> str:
    status = getattr(error, "status", "")
    if status:
        return str(status)
    reason = getattr(error, "reason", "")
    if reason:
        return str(reason)
    return ""


def _message_for_status(status: ConnectionStatus) -> str:
    messages = {
        ConnectionStatus.AUTHENTICATION_ERROR: (
            "Gemini authentication failed. Check that the API key is valid."
        ),
        ConnectionStatus.MODEL_UNAVAILABLE: (
            "The selected Gemini model is unavailable for this API key or API version."
        ),
        ConnectionStatus.RATE_LIMITED: (
            "Gemini rate limits were reached. Wait and try again later."
        ),
        ConnectionStatus.TEMPORARY_ERROR: (
            "Gemini is temporarily unavailable. Try again later."
        ),
        ConnectionStatus.UNKNOWN_ERROR: (
            "Gemini connection failed with an unexpected provider error."
        ),
    }
    return messages.get(status, "Gemini connection failed.")
