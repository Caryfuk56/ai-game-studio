import pytest

from game_studio.config import llm as llm_config
from game_studio.domain.llm import ConnectionStatus, ModelProfile
from game_studio.services import llm as llm_service

FAKE_API_KEY = "secret-test-key"


class FakeModel:
    def invoke(self, input):  # noqa: ANN001
        return "OK"


class FakeProviderError(Exception):
    def __init__(self, code: int | None = None, status: str = "") -> None:
        super().__init__(f"provider failed with {FAKE_API_KEY}")
        self.code = code
        self.status = status


class FakeTimeoutError(TimeoutError):
    pass


def test_missing_api_key_returns_result_without_calling_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.delenv(llm_config.GOOGLE_API_KEY_ENV_VAR, raising=False)
    called = False

    def factory(model_name: str, api_key: str) -> FakeModel:
        nonlocal called
        called = True
        return FakeModel()

    result = llm_service.test_connection(model_factory=factory)

    assert called is False
    assert result.success is False
    assert result.status is ConnectionStatus.MISSING_API_KEY
    assert result.profile is ModelProfile.CHEAP
    assert result.model == "gemini-3.5-flash-lite"


def test_successful_connection_uses_fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, FAKE_API_KEY)

    result = llm_service.test_connection(model_factory=lambda model, key: FakeModel())

    assert result.success is True
    assert result.status is ConnectionStatus.SUCCESS
    assert result.profile is ModelProfile.CHEAP


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (FakeProviderError(code=403), ConnectionStatus.AUTHENTICATION_ERROR),
        (FakeProviderError(code=404), ConnectionStatus.MODEL_UNAVAILABLE),
        (FakeProviderError(code=429), ConnectionStatus.RATE_LIMITED),
        (FakeProviderError(code=503), ConnectionStatus.TEMPORARY_ERROR),
        (RuntimeError("unexpected"), ConnectionStatus.UNKNOWN_ERROR),
    ],
)
def test_provider_errors_are_translated_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected_status: ConnectionStatus,
) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, FAKE_API_KEY)

    class FailingModel:
        def invoke(self, input):  # noqa: ANN001
            raise error

    result = llm_service.test_connection(
        model_factory=lambda model, key: FailingModel()
    )

    assert result.status is expected_status
    assert result.success is False
    assert FAKE_API_KEY not in result.message


def test_timeout_errors_are_temporary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, FAKE_API_KEY)

    class FailingModel:
        def invoke(self, input):  # noqa: ANN001
            raise FakeTimeoutError("request timed out")

    result = llm_service.test_connection(
        profile=ModelProfile.STANDARD,
        model_factory=lambda model, key: FailingModel(),
    )

    assert result.status is ConnectionStatus.TEMPORARY_ERROR
    assert result.profile is ModelProfile.STANDARD
    assert result.model == "gemini-3.6-flash"


def test_get_model_uses_generation_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, FAKE_API_KEY)
    calls = []

    def fake_create(model_name, api_key, *, timeout_seconds, max_retries):  # noqa: ANN001
        calls.append((model_name, api_key, timeout_seconds, max_retries))
        return FakeModel()

    monkeypatch.setattr(llm_service, "_create_gemini_model", fake_create)

    model = llm_service.get_model(ModelProfile.REASONING)

    assert isinstance(model, FakeModel)
    assert calls == [
        (
            "gemini-3.6-flash",
            FAKE_API_KEY,
            llm_service.GENERATION_TIMEOUT_SECONDS,
            llm_service.GENERATION_MAX_RETRIES,
        )
    ]


def test_connection_check_uses_short_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm_config, "load_environment", lambda: None)
    monkeypatch.setenv(llm_config.GOOGLE_API_KEY_ENV_VAR, FAKE_API_KEY)
    calls = []

    def fake_create(model_name, api_key, *, timeout_seconds, max_retries):  # noqa: ANN001
        calls.append((model_name, api_key, timeout_seconds, max_retries))
        return FakeModel()

    monkeypatch.setattr(llm_service, "_create_gemini_model", fake_create)

    result = llm_service.test_connection()

    assert result.success is True
    assert calls == [
        (
            "gemini-3.5-flash-lite",
            FAKE_API_KEY,
            llm_service.CONNECTION_TIMEOUT_SECONDS,
            llm_service.CONNECTION_MAX_RETRIES,
        )
    ]
