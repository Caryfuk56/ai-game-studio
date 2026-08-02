# Add Gemini Settings Page

## Goal

Add the first LLM configuration slice for Agent Game Studio: Gemini-only model profile configuration, environment-based API key loading, a small Streamlit Settings page, and a Streamlit-independent LLM service boundary that can create a configured Gemini chat model and run a bounded connection test.

## Context

Repository finding:
- The first completed implementation is committed as `e6f8bab 001: init project`.
- The repository currently contains a minimal Streamlit entry point in `app.py`, UI rendering in `src/game_studio/ui/streamlit_app.py`, health logic in `src/game_studio/health.py`, and tests in `tests/`.
- `pyproject.toml` currently defines only `streamlit>=1.60,<2` as a runtime dependency and `pytest`/`ruff` as development dependencies.
- No `config`, `domain`, `services`, settings, LLM, Gemini, model-profile, or Streamlit navigation abstractions exist yet.
- `.env.example` currently says no environment variables are required.
- `.gitignore` already ignores `.env` and `.env.*` while allowing `.env.example`, so local secret files are protected from normal git adds.
- No lockfile exists in the repository.

Installed dependency finding:
- `streamlit==1.60.0`
- `pytest==9.1.1`
- `ruff==0.15.22`
- `langchain`, `langchain-google-genai`, `google-genai`, `python-dotenv`, and `pydantic` are not installed.

Implementation diary finding:
- `.ai/diary/implementation.md` records that the first slice added the minimal package, Streamlit entry point, health check, install/lint/test docs, and explicitly deferred workflow/LLM/generated-game features.

Documentation verified on 2026-08-02:
- LangChain's Google Gemini integration documents `langchain-google-genai`, `ChatGoogleGenerativeAI`, `model=...`, `api_key=...`, `.invoke(...)`, and Gemini Developer API usage with `GOOGLE_API_KEY`; it also states the integration checks `GOOGLE_API_KEY` first and `GEMINI_API_KEY` as fallback: https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai
- LangChain reference for `ChatGoogleGenerativeAI` v4.2.7 confirms Developer API setup, `api_key`, `GOOGLE_API_KEY`, backend auto-detection, and Vertex-related environment variables: https://reference.langchain.com/python/langchain-google-genai/chat_models/ChatGoogleGenerativeAI
- Google Gemini model docs list stable model codes `gemini-2.5-pro`, `gemini-2.5-flash`, and `gemini-2.5-flash-lite`; Google model-version docs recommend stable model strings for production and distinguish them from moving `latest` aliases: https://ai.google.dev/gemini-api/docs/models
- Google model-specific docs describe `gemini-2.5-pro` as stable and reasoning-oriented, `gemini-2.5-flash` as stable price-performance, and `gemini-2.5-flash-lite` as stable cost-efficient/low-latency: https://ai.google.dev/gemini-api/docs/models/gemini-2.5-pro, https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash, https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash-lite
- Google Gemini troubleshooting docs list common error statuses including `PERMISSION_DENIED`, `NOT_FOUND`, `RESOURCE_EXHAUSTED`, and `UNAVAILABLE`, and recommend bounded retry/backoff for transient errors: https://ai.google.dev/gemini-api/docs/troubleshooting
- Google GenAI Python SDK documentation identifies `google.genai.errors.APIError` as the provider error type with `code` and `message` fields: https://github.com/googleapis/python-genai
- Streamlit 1.60 docs recommend `st.Page` and `st.navigation` for multipage apps; `st.navigation` must be called from the entrypoint/router and the returned page must be run with `.run()`: https://docs.streamlit.io/develop/concepts/multipage-apps/page-and-navigation
- `python-dotenv` 1.2.2 is current and supports Python >=3.10: https://pypi.org/project/python-dotenv/
- Pydantic 2.13.4 is the current stable non-prerelease and supports Python >=3.9: https://pypi.org/project/pydantic/

Assumption:
- Use the Gemini Developer API, not Vertex AI, for this MVP. The plan should avoid setting or relying on Vertex-specific environment variables.
- Use `GOOGLE_API_KEY` as the documented environment variable because LangChain treats it as primary and the current docs recommend it. Do not also introduce `GEMINI_API_KEY` in the app contract for this task unless the Coder has a strong compatibility reason.
- Use Streamlit session state as the persistence strategy for model selector choices in this iteration. It is simplest, keeps secrets in environment variables, avoids local file schema/version concerns, and is sufficient before workflow persistence exists. The trade-off is that selections reset per browser session.

## Scope

- Add Gemini/LangChain dependencies needed for a single-provider LLM slice.
- Add `.env` loading from the repository root for local development.
- Update `.env.example` with `GOOGLE_API_KEY=` and no real secret.
- Add stable typed contracts for LLM provider, model profiles, selected model settings, and connection test results.
- Define supported Gemini model identifiers once in a central module and reuse them for validation, UI select boxes, and model creation.
- Add profile-to-model defaults:
  - `reasoning`: `gemini-2.5-pro`
  - `standard`: `gemini-2.5-flash`
  - `cheap`: `gemini-2.5-flash-lite`
- Add a Gemini-only LLM service boundary with behavior equivalent to `get_model(profile, settings=None)` and `test_connection(profile=ModelProfile.CHEAP, settings=None)`.
- Add bounded connection testing with clear application-level result statuses and no secret leakage.
- Add Streamlit navigation with Home and Settings pages.
- Add a Settings page that shows provider name, API key configured/not configured, three model selectors, and a connection test button/result.
- Add offline unit tests for contracts, validation, model resolution, missing-key behavior, successful fake connection, provider error translation, API key leakage prevention, and Streamlit-independent settings/session logic.
- Update README documentation for Gemini API key setup, `.env` usage, Settings page, offline tests, optional manual connection check, and free-tier/rate-limit notes.

## Out of scope

- OpenAI, Anthropic, Vertex AI, or generic multi-provider framework support.
- Automatic provider fallback or automatic switching between cheap/standard/reasoning models.
- LangGraph nodes, workflow state, agent prompts, generated-game repository creation, or workspace management.
- Token-cost accounting, streaming, tool calling, benchmarking, model discovery calls, or arbitrary custom model identifiers.
- Database persistence or local persistent settings files.
- Treating the Gemini connection check as the whole-application health status.

## Existing code to reuse

- Reuse `app.py` as the Streamlit entry point, but convert it into a navigation router.
- Reuse `src/game_studio/ui/streamlit_app.py` as the Home page renderer for the existing health status.
- Reuse `.gitignore` secret protection pattern; do not weaken the `.env` ignore rules.
- Reuse current pytest/Ruff configuration and validation commands from `pyproject.toml`.

No suitable existing configuration, settings, model-profile, service, or settings-page abstractions were found.

## Proposed changes

1. Update dependencies and environment example.
   - Affected files: `pyproject.toml`, `.env.example`, `README.md`.
   - Add runtime dependencies:
     - `langchain-google-genai>=4.2,<5`
     - `python-dotenv>=1.2,<2`
     - `pydantic>=2.13,<3`
   - Do not add the deprecated `google-generativeai` package.
   - `langchain-google-genai` will bring the current Google GenAI SDK and LangChain core dependencies needed by `ChatGoogleGenerativeAI`.
   - Update `.env.example` to include only:
     - `GOOGLE_API_KEY=`
   - Keep `.env` ignored in `.gitignore`.

2. Add domain-level LLM contracts.
   - Affected files:
     - `src/game_studio/domain/__init__.py`
     - `src/game_studio/domain/llm.py`
   - Add stable enums:
     - `LlmProvider` with only `GEMINI = "gemini"`.
     - `ModelProfile` with `REASONING = "reasoning"`, `STANDARD = "standard"`, and `CHEAP = "cheap"`.
     - `ConnectionStatus` with values for `success`, `missing_api_key`, `authentication_error`, `model_unavailable`, `rate_limited`, `temporary_error`, and `unknown_error`.
   - Add typed result/settings contracts:
     - `LlmModelSelection` containing model names for the three profiles.
     - `LlmConnectionResult` containing `status`, `success`, `message`, `provider`, `profile`, and `model`.
   - Prefer Pydantic `BaseModel` for `LlmModelSelection` and `LlmConnectionResult` so model options are validated explicitly. Keep these models independent of Streamlit and LangChain objects.

3. Add centralized Gemini model configuration and validation.
   - Affected files:
     - `src/game_studio/config/__init__.py`
     - `src/game_studio/config/llm.py`
     - optionally `src/game_studio/config/settings.py` if the Coder keeps secret-loading helpers separate.
   - Define the supported model options once, for example as a tuple of immutable option objects:
     - `gemini-2.5-pro`
     - `gemini-2.5-flash`
     - `gemini-2.5-flash-lite`
   - Each option should have an identifier and human-readable label suitable for Streamlit select boxes.
   - Define `DEFAULT_MODEL_SELECTION`.
   - Provide helper functions for:
     - `get_supported_model_ids() -> tuple[str, ...]`
     - `get_model_options() -> tuple[GeminiModelOption, ...]`
     - `validate_model_id(model_id: str) -> str`
     - `resolve_model_name(profile: ModelProfile, selection: LlmModelSelection | None = None) -> str`
     - `load_environment() -> None` or equivalent, using `python-dotenv` to load root `.env` without overriding already-set environment variables.
     - `get_google_api_key() -> str | None`
     - `has_google_api_key() -> bool`
   - The model identifiers must not be duplicated in UI or service modules.
   - The config module must not import Streamlit.

4. Add the Gemini LLM service boundary.
   - Affected files:
     - `src/game_studio/services/__init__.py`
     - `src/game_studio/services/llm.py`
   - Define a small service with functions conceptually equivalent to:
     - `get_model(profile: ModelProfile, selection: LlmModelSelection | None = None)`
     - `test_connection(profile: ModelProfile = ModelProfile.CHEAP, selection: LlmModelSelection | None = None, model_factory: Callable[..., Any] | None = None) -> LlmConnectionResult`
   - `get_model` should:
     - load environment configuration,
     - read `GOOGLE_API_KEY`,
     - resolve the selected model from the centralized config,
     - create `ChatGoogleGenerativeAI(model=model_name, api_key=api_key, max_retries=1, timeout=...)`.
   - `test_connection` should:
     - default to the `cheap` profile,
     - return `missing_api_key` before constructing a provider client if the key is absent,
     - send a tiny deterministic prompt such as `"Reply with OK."`,
     - use bounded retry behavior only through the configured model/client retry setting,
     - translate provider exceptions into `LlmConnectionResult` without exposing the API key or raw unsafe provider payloads.
   - To keep tests offline, allow dependency injection of a fake model factory or fake model object. The interface can be implementation-specific, but tests must not need a live Gemini API call.
   - Keep provider-specific imports and exception translation inside `services/llm.py`, not in Streamlit.

5. Add Streamlit-independent UI settings state helpers.
   - Affected file:
     - `src/game_studio/ui/session.py`
   - This module may import Streamlit because it is UI infrastructure.
   - Provide helpers to initialize and retrieve a validated `LlmModelSelection` from `st.session_state`.
   - The helper should store only model identifiers, never API keys.
   - Invalid or missing session values should fall back to `DEFAULT_MODEL_SELECTION` rather than raising in the UI.
   - Keep validation in config/domain modules so tests can cover settings behavior without rendering a Streamlit page.

6. Convert the Streamlit app to multipage navigation.
   - Affected files:
     - `app.py`
     - `src/game_studio/ui/streamlit_app.py`
     - `src/game_studio/ui/settings_page.py`
   - `app.py` should become the single `st.navigation` entrypoint/router, following Streamlit 1.60 docs.
   - Keep the existing Home page behavior from `streamlit_app.py`: title `Agent Game Studio` and application health status.
   - Add a Settings page callable that:
     - displays provider name `Google Gemini`,
     - displays whether `GOOGLE_API_KEY` is configured without showing the value,
     - renders one select box per `ModelProfile`,
     - uses centralized `get_model_options()` for options and labels,
     - writes selected model identifiers to session state,
     - has a connection test button using the `cheap` profile by default,
     - displays success/error feedback based on `LlmConnectionResult`.
   - Do not initialize Gemini, load secrets directly, or translate exceptions inside the page.

7. Update tests.
   - Affected files:
     - existing `tests/test_imports.py`
     - new `tests/test_llm_config.py`
     - new `tests/test_llm_service.py`
     - new `tests/test_ui_settings.py`
   - Update import tests to cover new domain/config/service/UI modules without starting Streamlit.
   - Keep all default tests offline.

8. Update documentation.
   - Affected file: `README.md`.
   - Document:
     - copy `.env.example` to `.env`,
     - set `GOOGLE_API_KEY` without committing `.env`,
     - obtain a Gemini API key from Google AI Studio,
     - start the app and open Settings from navigation,
     - select models using dropdowns only,
     - run the connection check,
     - the default test suite uses fakes/mocks and does not call Gemini,
     - optional manual live connection check requires a valid API key,
     - free-tier availability/rate limits vary by account, region, model, and usage tier; rate-limit errors should be surfaced as provider connectivity feedback.

## Data contracts

Add `src/game_studio/domain/llm.py` with:

- `LlmProvider(StrEnum)`
  - `GEMINI = "gemini"`
- `ModelProfile(StrEnum)`
  - `REASONING = "reasoning"`
  - `STANDARD = "standard"`
  - `CHEAP = "cheap"`
- `ConnectionStatus(StrEnum)`
  - `SUCCESS = "success"`
  - `MISSING_API_KEY = "missing_api_key"`
  - `AUTHENTICATION_ERROR = "authentication_error"`
  - `MODEL_UNAVAILABLE = "model_unavailable"`
  - `RATE_LIMITED = "rate_limited"`
  - `TEMPORARY_ERROR = "temporary_error"`
  - `UNKNOWN_ERROR = "unknown_error"`
- `LlmModelSelection(BaseModel)`
  - `reasoning: str`
  - `standard: str`
  - `cheap: str`
  - Validate each field against the centralized supported Gemini model IDs.
- `LlmConnectionResult(BaseModel)`
  - `success: bool`
  - `status: ConnectionStatus`
  - `message: str`
  - `provider: LlmProvider = LlmProvider.GEMINI`
  - `profile: ModelProfile`
  - `model: str`

Add `src/game_studio/config/llm.py` with:

- `GeminiModelOption(frozen=True dataclass or Pydantic frozen model)`
  - `model_id: str`
  - `label: str`
  - `description: str`
- `SUPPORTED_GEMINI_MODELS`
- `DEFAULT_MODEL_SELECTION`
- validation and resolution helpers listed above.

The Coder may adjust exact class/function names when needed for clarity, but the profile/provider/result boundaries must remain stable and typed.

## Error handling

- Missing `GOOGLE_API_KEY` must return an application-level `LlmConnectionResult` with `MISSING_API_KEY`; do not raise into Streamlit.
- Authentication/permission failures should map to `AUTHENTICATION_ERROR`.
- Unknown or unavailable model errors such as `404 NOT_FOUND` or invalid model arguments should map to `MODEL_UNAVAILABLE`.
- `429 RESOURCE_EXHAUSTED` should map to `RATE_LIMITED`.
- Transient provider/server errors such as `503 UNAVAILABLE`, deadline/timeouts, and retry exhaustion should map to `TEMPORARY_ERROR`.
- Any unexpected provider exception should map to `UNKNOWN_ERROR`.
- Returned messages must be sanitized:
  - never include `GOOGLE_API_KEY`,
  - never include the full raw exception if it might contain secrets,
  - include enough context for the user to act, such as "API key is missing", "model is unavailable", or "rate limit reached".
- Retry behavior must be bounded. Use a small `max_retries` value such as `1` for the connection test/model factory rather than adding custom unbounded retry loops.

## Tests

Add or update tests for:

- `tests/test_llm_config.py`
  - `ModelProfile` contains exactly `reasoning`, `standard`, and `cheap`.
  - Supported Gemini model IDs are centralized and include the three selected stable IDs.
  - Default profile mapping resolves to `gemini-2.5-pro`, `gemini-2.5-flash`, and `gemini-2.5-flash-lite`.
  - Invalid model IDs fail validation.
  - `.env` loading and API-key availability can be tested with `monkeypatch` without reading real secrets.

- `tests/test_llm_service.py`
  - Missing API key returns `MISSING_API_KEY` and does not call the model factory.
  - Successful fake model invocation returns `SUCCESS`.
  - Authentication, unavailable model, rate-limit, temporary, and unknown provider errors are translated to the expected statuses.
  - Error messages do not include a fake API key value.
  - `test_connection` defaults to the `cheap` profile.

- `tests/test_ui_settings.py`
  - Streamlit-independent settings helpers initialize defaults.
  - Session/model-selection logic rejects or replaces invalid model IDs with defaults.
  - The Settings page option data comes from the central config helpers, not duplicated literals.
  - These tests should not render Streamlit or call Gemini; use monkeypatch/fakes if `st.session_state` helpers are tested.

- `tests/test_imports.py`
  - Import new `domain.llm`, `config.llm`, `services.llm`, `ui.session`, and `ui.settings_page`.
  - Import `app` without starting a Streamlit server.

Mocks/fakes:
- Use fake model classes with an `.invoke(...)` method for successful and failing connection tests.
- Use monkeypatch to simulate environment variables and provider exceptions.

Do not add a default test that calls the live Gemini API.

Optional manual test:
- A manually run Streamlit connection check with a real `GOOGLE_API_KEY` may be documented, but it must not be part of `python -m pytest`.

## Validation commands

Run after implementation:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

If the local `python` launcher is still unavailable in this environment, use the working virtual-environment interpreter or `uv run --extra dev` and report the substitution clearly.

Manual UI smoke check:

```powershell
streamlit run app.py
```

Optional live Gemini check:
- Copy `.env.example` to `.env`.
- Set `GOOGLE_API_KEY`.
- Open the Settings page and click the connection test button.

## Acceptance criteria

- [ ] Gemini is the only supported provider.
- [ ] `GOOGLE_API_KEY` is loaded from environment configuration and never displayed.
- [ ] `.env.example` documents `GOOGLE_API_KEY=` without a real secret.
- [ ] `.gitignore` continues to prevent committing local `.env` files.
- [ ] `reasoning`, `standard`, and `cheap` profiles are represented by a stable typed contract.
- [ ] Supported Gemini model IDs are defined once and reused for validation, select boxes, and model creation.
- [ ] Defaults map `reasoning` to `gemini-2.5-pro`, `standard` to `gemini-2.5-flash`, and `cheap` to `gemini-2.5-flash-lite`.
- [ ] Model selectors use predefined options only; no free-text model input exists.
- [ ] Streamlit has Home and Settings navigation.
- [ ] Settings displays provider name, API-key availability, model selectors, and connection-test feedback.
- [ ] The LLM service boundary resolves models, creates `ChatGoogleGenerativeAI`, and performs a bounded connection test.
- [ ] Missing key, auth, unavailable model, rate-limit, temporary, and unknown errors are translated into clear application-level results.
- [ ] Returned errors do not leak API keys or raw secret values.
- [ ] Unit tests cover config contracts, validation, model resolution, missing key, fake success, provider error translation, no key leakage, and Streamlit-independent settings logic.
- [ ] The default test suite does not call the live Gemini API.
- [ ] README explains API key setup, Settings page usage, offline tests, optional live check, and free-tier/rate-limit expectations.
- [ ] No OpenAI/Anthropic support, LangGraph nodes, persistence database, generated-game workspace creation, streaming, tool calling, benchmarking, or arbitrary model identifiers are added.

## Risks and notes

- Google Gemini model availability can vary by region, account tier, and API version. The plan uses currently documented stable Gemini 2.5 model identifiers and avoids moving `latest` aliases.
- LangChain docs show newer Gemini 3 examples, but official Google model pages still document stable Gemini 2.5 Pro/Flash/Flash-Lite identifiers. The selected MVP defaults favor stable, documented, non-preview identifiers and a cheap free-tier-friendly connection default.
- Streamlit session state is intentionally temporary. This keeps the first settings slice simple, but selected models reset with a new browser session and are not yet available to non-UI workflow runs unless passed explicitly as `LlmModelSelection`.
- `python-dotenv` should load `.env` for local development only. Production/deployment should provide `GOOGLE_API_KEY` through the environment.
- The plan introduces the first `domain`, `config`, and `services` modules because they now have real responsibilities. Do not create the broader AGENTS.md skeleton beyond these used files.
