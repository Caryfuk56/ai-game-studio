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

## Configure Gemini

Copy the example environment file and add a Gemini API key:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set:

```text
GOOGLE_API_KEY=your-api-key
```

Do not commit `.env`. It is ignored by git. You can create a Gemini API key in
Google AI Studio. Free-tier availability and rate limits vary by account, region,
model, and usage tier.

## Run The UI

Start the Streamlit application from the repository root:

```powershell
streamlit run app.py
```

The page should display `Agent Game Studio` and a simple healthy/unhealthy
status.

Open the Settings page from the Streamlit navigation to view Gemini
configuration, choose predefined models for the reasoning, standard, and cheap
profiles, and run the Gemini connection check. The API key value is never shown.

## Create Projects

Open `New Project` and describe the computer game you want to create. The
application validates the request before sending it to the Director. If the
request is usable, the Director creates a structured project brief and the
application renders it as Markdown.

Project files are stored locally:

```text
workspaces/
└── projects/
    └── <project-id>/
        ├── project.json
        ├── studio/
        │   └── project-brief.md
        ├── repository/
        └── logs/
```

The project registry lives at:

```text
workspaces/projects.json
```

The registry stores only listing metadata, such as project ID, title, status,
directory name, and timestamps. Complete generated documents stay inside the
project workspace.

Brief statuses:

- `needs_clarification`: the idea is a plausible game, but the Director needs
  more information.
- `accepted`: the project brief is sufficient for the next studio phase.
- `rejected`: the request is not usable for this studio workflow.

When clarification is needed, add feedback on the New Project or project
workspace page. The Director receives the original request, current structured
brief, previous feedback, and new feedback. Brief revision attempts are bounded
to keep the MVP workflow controlled.

Open `Projects` to see existing local projects and open a project workspace.
The initial workspace renders only the Project brief document and supports brief
revision feedback when the project still needs clarification.

Project metadata is local JSON storage for a single-user MVP. It is not intended
for concurrent multi-user editing.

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

The default tests are offline and use fakes or environment monkeypatching for
Gemini behavior. A live Gemini connection check is manual: configure
`GOOGLE_API_KEY`, run the UI, open Settings, and click the connection test
button.
