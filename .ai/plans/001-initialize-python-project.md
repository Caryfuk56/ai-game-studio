# Initialize Python Project

## Goal

Create the smallest runnable vertical slice of Agent Game Studio: an installable Python package, a minimal Streamlit UI, testable health-check logic outside Streamlit, basic tests, validation commands and setup documentation.

## Context

Repository finding:
- The repository currently contains `AGENTS.md` and `.ai/agents/*.md`.
- `.ai/diary/implementation.md` exists and is empty.
- No `pyproject.toml`, `README.md`, `app.py`, `src/`, `tests/`, `workspaces/` or `artifacts/` files/directories currently exist.
- `rg` found no existing `health`, `game_studio`, Streamlit, pytest, Ruff or project configuration implementation to reuse.

Documentation verified on 2026-08-02:
- PyPA documents `pyproject.toml` as the place for `[build-system]`, `[project]` metadata and tool configuration, and recommends including `[build-system]`: https://packaging.python.org/en/latest/guides/writing-pyproject-toml/
- Streamlit docs show local install/run flow with `pip install streamlit` and `streamlit run <script>` / `streamlit hello`: https://docs.streamlit.io/get-started/installation
- Streamlit sanity-check docs currently list Python 3.10 through 3.14 support: https://docs.streamlit.io/knowledge-base/using-streamlit/sanity-checks
- PyPI metadata for Streamlit 1.60.0 lists Python classifiers through 3.14 and requires Python >=3.10: https://pypi.org/pypi/streamlit/1.60.0/json
- pytest docs describe invoking tests with `pytest` and default test discovery for `test_*.py` / `*_test.py`: https://doc.pytest.org/en/latest/how-to/usage.html
- PyPI metadata for pytest 9.1.1 lists Python >=3.10: https://pypi.org/project/pytest/
- Ruff project docs/PyPI describe `ruff check`, `ruff format`, `pyproject.toml` support and current 0.15.22 release: https://pypi.org/project/ruff/

Assumption:
- Use Python `>=3.12` to match `AGENTS.md`, while dependency metadata currently supports that version.
- Use `pip` plus editable install for the initial documentation, because no package manager convention exists in the repository yet.

## Scope

- Add project metadata and dependency configuration.
- Create the minimal `src/game_studio` package needed for a Hello World app.
- Add a pure, testable health-check function outside Streamlit.
- Add a minimal Streamlit application that displays the title and healthy/unhealthy status.
- Add basic import and health-check tests.
- Configure initial lint, format and test commands.
- Document install, UI run and validation commands.
- Add placeholder runtime-root directories required by the project boundary only if needed as `.gitkeep` directories.

## Out of scope

- LangGraph workflow nodes, graph state, routing or human checkpoints.
- LangChain, LLM clients, prompts or structured model outputs.
- Generated-game workspace creation beyond optional root `.gitkeep` placeholders.
- Persistence, artifact packaging, command runners, git services or QA repair loops.
- FastAPI, Flask or any separate HTTP server for `/health`.
- Authentication, deployment, database setup or cloud configuration.

## Existing code to reuse

No suitable existing application code, package structure, tests or configuration were found. Reuse only the architectural boundaries and constraints from `AGENTS.md` and `.ai/agents/planner.md`.

## Proposed changes

1. Add Python project metadata and tool configuration.
   - Affected files: `pyproject.toml`.
   - Use a `src` layout with package name `game_studio`.
   - Set `requires-python = ">=3.12"`.
   - Runtime dependency: `streamlit>=1.60,<2`.
   - Development optional dependencies: `pytest>=9.1,<10`, `ruff>=0.15,<0.16`.
   - Use `setuptools.build_meta` as the build backend via `[build-system]`, since it is a conventional low-friction backend and the project does not need Hatch/Poetry-specific features.
   - Configure Ruff for Python 3.12, `src` and `tests`.
   - Configure pytest to discover tests under `tests`.

2. Add minimal package files.
   - Affected files:
     - `src/game_studio/__init__.py`
     - `src/game_studio/health.py`
   - `__init__.py` should expose only a simple package version or remain minimal.
   - `health.py` should own application health logic and must not import Streamlit.

3. Implement health-check application logic.
   - Affected file: `src/game_studio/health.py`.
   - Provide a small typed function, for example `get_health_status() -> HealthStatus`.
   - Keep the return value deterministic and serializable.
   - For the initial vertical slice, healthy should mean the application package can load and no startup prerequisite has failed.
   - Include enough information for UI rendering, such as status label/message and a boolean health flag.

4. Add the Streamlit entry point.
   - Affected files:
     - `app.py`
     - optionally `src/game_studio/ui/__init__.py`
     - optionally `src/game_studio/ui/streamlit_app.py`
   - Keep `app.py` as a thin Streamlit entry point so `streamlit run app.py` works from the repository root.
   - UI code should import health logic from `game_studio.health`.
   - Display the project title `Agent Game Studio`.
   - Display a simple status indicator with healthy/unhealthy wording derived from the health result.
   - Streamlit must render state only; it must not own health-check business logic.

5. Add tests.
   - Affected files:
     - `tests/test_health.py`
     - `tests/test_imports.py`
     - optionally `tests/conftest.py` only if needed.
   - Test that health logic returns a healthy status with expected stable fields.
   - Test that `game_studio`, `game_studio.health` and `app` can be imported.
   - Do not require launching Streamlit in the default test suite.

6. Add project hygiene files.
   - Affected files:
     - `.gitignore`
     - `.env.example`
     - `workspaces/.gitkeep`
     - `artifacts/.gitkeep`
   - Ignore Python caches, virtual environments, pytest/Ruff caches, build outputs, `.env` and generated runtime contents under `workspaces/` and `artifacts/` while preserving `.gitkeep`.
   - `.env.example` can be minimal and must not include secrets.

7. Document setup and validation.
   - Affected file: `README.md`.
   - Include commands to create and activate a virtual environment, install with development dependencies, run the Streamlit UI and run validation.
   - Document the supported commands:
     - `python -m pytest`
     - `python -m ruff check .`
     - `python -m ruff format --check .`
     - `streamlit run app.py`

## Data contracts

Add one small health status contract in `src/game_studio/health.py`.

Preferred minimal shape:
- `HealthStatus` as a frozen dataclass with:
  - `healthy: bool`
  - `label: str`
  - `message: str`
- `get_health_status() -> HealthStatus`

Do not use Pydantic for this initial contract unless the Coder finds an immediate validation need. The task does not yet exchange LLM or workflow state data.

## Error handling

- The initial `get_health_status()` should not hide exceptions from external checks because there should be no external checks yet.
- If the Coder chooses to wrap future-looking checks, failures must be represented as `HealthStatus(healthy=False, ...)` and must not be silently swallowed.
- Import failures should surface normally in tests.

## Tests

- `tests/test_health.py`
  - Assert `get_health_status()` returns `healthy is True`.
  - Assert `label` and `message` are non-empty strings.
  - Assert the return object has the expected stable attributes.
- `tests/test_imports.py`
  - Assert `import game_studio` succeeds.
  - Assert `import game_studio.health` succeeds.
  - Assert `import app` succeeds without starting a Streamlit server.

Mocks/fakes:
- None required.

Edge cases:
- Verify Streamlit is not required by `game_studio.health` imports, either by direct code review or by keeping the module dependency-free.

## Validation commands

Run after implementation:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Manual UI smoke check:

```powershell
streamlit run app.py
```

## Acceptance criteria

- [ ] `pyproject.toml` defines an installable Python project using `src` layout and Python `>=3.12`.
- [ ] Required dependencies are limited to Streamlit runtime plus pytest/Ruff development tooling.
- [ ] `src/game_studio` exists and imports cleanly.
- [ ] Health-check logic lives outside Streamlit and is directly unit tested.
- [ ] `app.py` launches a minimal Streamlit app displaying `Agent Game Studio` and a healthy/unhealthy status.
- [ ] Tests cover health-check behavior and application imports without launching a Streamlit server.
- [ ] Ruff lint and format-check configuration exists.
- [ ] README documents dependency installation, UI execution and validation commands.
- [ ] No FastAPI, HTTP server, LangGraph, LangChain, persistence or generated-game implementation is added.

## Risks and notes

- Streamlit imports in `app.py` can execute rendering calls during plain import. Keep top-level code minimal and prefer a `main()` function guarded by `if __name__ == "__main__":` only if it does not interfere with `streamlit run app.py`. If import-time Streamlit calls are unavoidable, adjust the import test to validate the package/UI module instead of starting server behavior.
- Exact latest dependency releases can move. The proposed version ranges keep the initial project current while avoiding accidental major-version upgrades.
- A later task should introduce LangGraph and Pydantic contracts when workflow state exists; adding them here would expand beyond the requested Hello World vertical slice.
