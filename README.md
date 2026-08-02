# Agent Game Studio

Agent Game Studio is a small Streamlit application that will grow into an
agentic workflow for creating weekend-sized playable games.

This first vertical slice only verifies that the Python package, UI entry point,
health check and validation tooling are wired together.

## Requirements

- Python 3.12 or newer
- pip

## Install

Create and activate a virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install the project with development dependencies:

```powershell
python -m pip install -e ".[dev]"
```

## Run The UI

Start the Streamlit application from the repository root:

```powershell
streamlit run app.py
```

The page should display `Agent Game Studio` and a simple healthy/unhealthy
status.

## Validate

Run the test suite:

```powershell
python -m pytest
```

Run linting:

```powershell
python -m ruff check .
```

Check formatting:

```powershell
python -m ruff format --check .
```

