# AGENTS.md

## Project purpose

This repository contains an agentic game studio that creates a small playable computer game from a human-provided idea.

The primary goal is to build a working weekend MVP, not a general-purpose autonomous software company.

The studio should:

1. accept a game idea from a human,
2. convert it into a limited product and game specification,
3. propose a technical design,
4. create an implementation plan,
5. generate the game in a separate repository,
6. run automated checks,
7. review the result against the approved requirements,
8. return the result to the human for feedback.

The generated game is a separate project and must not be implemented directly inside this repository.

## Technology stack

The studio backend uses:

* Python 3.12 or newer,
* LangChain for model integrations, prompts and structured outputs,
* LangGraph for workflow orchestration, state transitions and human checkpoints,
* Pydantic for structured data contracts,
* Streamlit for the studio user interface,
* pytest for automated tests.

Streamlit is the primary interface for the MVP. Do not create a separate web frontend or CLI unless explicitly requested.

The generated game may use another technology stack selected by the studio workflow, but the selection must respect project scope and approved constraints.

## Core principles

* Prefer the simplest solution that completes the MVP.
* Use deterministic Python code where an LLM decision is unnecessary.
* Do not introduce abstractions without an immediate use case.
* Do not expand the project scope without explicit approval.
* Do not add infrastructure intended only for hypothetical future requirements.
* Keep workflow execution bounded by iteration, cost and timeout limits.
* Treat all LLM outputs as untrusted input and validate them.
* Use structured outputs instead of parsing free-form text where practical.
* Keep generated code, studio code and runtime artifacts separated.
* Make failures visible. Do not silently ignore exceptions.
* Never execute arbitrary shell commands produced by an LLM.

## MVP boundaries

The initial version should support:

* one active game project per workflow execution,
* one generated game repository,
* a limited number of game design revisions,
* sequential development tasks,
* one coding agent at a time,
* automated lint, test and build checks,
* a limited repair loop,
* human approval after game design,
* human review after completion.

The initial version does not require:

* distributed agents,
* parallel coding agents,
* a vector database,
* long-term agent memory,
* user authentication,
* cloud deployment,
* multiplayer games,
* autonomous publishing,
* autonomous dependency installation without validation,
* unlimited repair attempts,
* support for arbitrary programming languages.

## Repository structure

```text
agent-game-studio/
├── AGENTS.md
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
│
├── .ai/
│   └── agents/
│       ├── architect.md
│       ├── planner.md
│       ├── coder.md
│       └── reviewer.md
│
├── app.py
│
├── src/
│   └── game_studio/
│       ├── __init__.py
│       │
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py
│       │
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   ├── enums.py
│       │   └── exceptions.py
│       │
│       ├── graph/
│       │   ├── __init__.py
│       │   ├── builder.py
│       │   ├── routing.py
│       │   └── state.py
│       │
│       ├── nodes/
│       │   ├── __init__.py
│       │   ├── director.py
│       │   ├── product_analyst.py
│       │   ├── game_designer.py
│       │   ├── scope_guardrail.py
│       │   ├── architect.py
│       │   ├── art_director.py
│       │   ├── level_designer.py
│       │   ├── planner.py
│       │   ├── coder.py
│       │   ├── automated_qa.py
│       │   └── reviewer.py
│       │
│       ├── prompts/
│       │   ├── product_analyst.md
│       │   ├── game_designer.md
│       │   ├── architect.md
│       │   ├── art_director.md
│       │   ├── level_designer.md
│       │   ├── planner.md
│       │   ├── coder.md
│       │   └── reviewer.md
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── llm.py
│       │   ├── repository.py
│       │   ├── workspace.py
│       │   ├── command_runner.py
│       │   ├── git.py
│       │   └── packaging.py
│       │
│       ├── validation/
│       │   ├── __init__.py
│       │   ├── scope.py
│       │   ├── level.py
│       │   └── outputs.py
│       │
│       └── ui/
│           ├── __init__.py
│           ├── streamlit_app.py
│           ├── session.py
│           └── components.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── fixtures/
│   └── conftest.py
│
├── workspaces/
│   └── .gitkeep
│
└── artifacts/
    └── .gitkeep
```

The structure may be simplified during the first implementation. Do not create empty modules only to match this diagram. Add directories when they gain a real responsibility.

## Generated game workspace

Each generated game must have its own isolated workspace.

Recommended structure:

```text
workspaces/
└── <project-id>/
    ├── studio-state.json
    ├── logs/
    ├── artifacts/
    └── repository/
        ├── README.md
        ├── GAME_SPEC.md
        ├── TECHNICAL_SPEC.md
        └── ...
```

The `repository` directory represents the generated game repository.

The studio must never mix its own source files with generated game files.

## Agent roles

Development of this repository is divided into four AI roles:

1. Architect
2. Planner
3. Coder
4. Reviewer

Detailed instructions for each role are stored in:

```text
.ai/agents/architect.md
.ai/agents/planner.md
.ai/agents/coder.md
.ai/agents/reviewer.md
```

An agent must follow both this file and its role-specific instructions.

When instructions conflict, use this priority:

1. explicit human instruction,
2. `AGENTS.md`,
3. role-specific file,
4. task description,
5. inferred conventions.

### Architect

The Architect analyzes requirements and proposes technical changes.

The Architect should:

* define system boundaries,
* identify affected modules,
* propose data contracts,
* describe LangGraph nodes and transitions,
* identify risks and trade-offs,
* prefer small, testable designs,
* avoid writing implementation code unless explicitly requested.

The Architect must not expand the requested scope.

### Planner

The Planner converts an approved design into executable implementation tasks.

The Planner should:

* create small, ordered tasks,
* identify dependencies,
* define acceptance criteria,
* name likely affected files,
* include required tests,
* separate blocking work from optional improvements.

Each task should be implementable and reviewable independently.

The Planner must not redesign the architecture unless the design is impossible or internally inconsistent.

### Coder

The Coder implements approved tasks.

The Coder should:

* follow the architecture and task acceptance criteria,
* make the smallest coherent change,
* preserve existing behavior unless change is required,
* add or update tests,
* run relevant checks,
* report anything that could not be verified.

The Coder must not perform unrelated refactoring.

The Coder must not create new dependencies without clear justification.

### Reviewer

The Reviewer evaluates implementation quality and compliance.

The Reviewer should inspect:

* correctness,
* compliance with requirements,
* architecture consistency,
* type safety,
* error handling,
* test coverage,
* workflow termination,
* security of command execution,
* unnecessary complexity,
* hidden scope expansion.

Findings should be classified as:

* blocking,
* high,
* minor.

The Reviewer should state whether the change is approved.

The Reviewer must not rewrite the implementation unless explicitly asked.

## Workflow design rules

LangGraph is used to model workflow state and transitions.

Each node should:

* have one clear responsibility,
* accept the shared state,
* return only state updates,
* avoid hidden mutable global state,
* produce structured and validated results,
* expose failures explicitly.

Routing logic should be deterministic where possible.

Examples of deterministic routing:

* test command succeeded or failed,
* maximum retry count reached,
* required approval exists,
* required document is missing,
* scope limit was exceeded.

Do not ask an LLM to make decisions that can be derived reliably from state.

## State management

The graph state is the source of truth for workflow execution.

State should contain serializable data such as:

* project identifier,
* user request,
* product brief,
* game design,
* technical specification,
* visual specification,
* level specification,
* development task backlog,
* current task,
* completed tasks,
* QA results,
* reviewer findings,
* human feedback,
* iteration counters,
* token or cost metadata,
* workflow status,
* event history.

Do not store active clients, open file handles, subprocesses or other runtime-only objects in persisted state.

Use Pydantic models or typed dictionaries for state contracts.

State updates must be explicit. Avoid mutating nested state objects in place.

## Human-in-the-loop checkpoints

The workflow must support pausing and resuming.

Required checkpoints:

1. game design approval,
2. final game review.

Human feedback must be classified before routing it.

Suggested categories:

* product change,
* game design change,
* technical change,
* visual change,
* bug report,
* approval,
* rejection.

Feedback should return to the earliest responsible stage, not directly to the coding agent by default.

## Scope and cost controls

Every workflow must have hard limits.

At minimum define:

* maximum design revisions,
* maximum development tasks,
* maximum repair cycles,
* maximum total LLM calls,
* maximum files per generated project,
* maximum files changed per task,
* command timeout,
* task timeout,
* workflow timeout.

Reaching a limit must produce a controlled failure state.

Do not retry indefinitely.

Do not hide limit failures by silently resetting counters.

## LLM usage

Use one shared model factory or client service.

Model configuration must not be scattered across nodes.

Prompts should be stored separately from orchestration code when they are substantial.

Prefer structured output models for:

* product briefs,
* game designs,
* technical specifications,
* task plans,
* review reports,
* routing decisions that genuinely require model judgment.

Validate all model output before placing it into graph state.

A failed structured output should produce a controlled error or bounded retry.

Do not send the complete repository to the model when only a few files are relevant.

## Command execution safety

Generated game code is untrusted.

The command runner must:

* execute only approved commands,
* use an explicit working directory,
* enforce a timeout,
* capture stdout,
* capture stderr,
* capture the exit code,
* reject shell chaining and arbitrary shell scripts,
* prevent access to secrets,
* avoid inheriting unnecessary environment variables.

Do not directly execute a command returned by an LLM.

Allowed commands should be constructed by trusted studio code according to the selected stack.

For the MVP, local process isolation is acceptable for development, but it must not be described as secure sandboxing.

## Python coding standards

Follow modern Python practices.

### General

* Target Python 3.12 or newer.
* Use type annotations for public functions and important internal boundaries.
* Prefer small functions with one responsibility.
* Prefer composition over deep inheritance.
* Prefer immutable data where practical.
* Avoid global mutable state.
* Avoid unnecessary metaprogramming.
* Avoid generic utility modules containing unrelated functions.
* Use descriptive names instead of abbreviations.

### Formatting and linting

Use a consistent toolchain, preferably:

* Ruff for linting and formatting,
* mypy or Pyright for static type checking,
* pytest for testing.

Do not disable lint rules globally to avoid fixing a local problem.

### Imports

Use this order:

1. standard library,
2. third-party packages,
3. local application imports.

Avoid wildcard imports.

Avoid circular imports by keeping domain models independent from infrastructure modules.

### Functions

* Keep function signatures explicit.
* Avoid boolean parameters when an enum or separate function is clearer.
* Raise meaningful domain exceptions.
* Do not return `None` to represent multiple unrelated failure states.
* Keep side effects near infrastructure boundaries.

### Classes

Create a class only when it owns meaningful state or behavior.

Do not introduce service classes that only wrap one stateless function without adding abstraction value.

### Exceptions

* Catch exceptions only when the code can handle, enrich or translate them.
* Preserve the original exception as the cause when wrapping it.
* Never use an empty `except`.
* Never silently discard subprocess, model or validation errors.

### Logging

Use structured logging where practical.

Logs should include useful identifiers such as:

* project ID,
* workflow run ID,
* node name,
* task ID,
* iteration number.

Do not log API keys, tokens, full environment variables or sensitive prompt content.

## Data models

Use explicit Pydantic models for contracts exchanged between agents and workflow nodes.

Models should:

* reject invalid enum values,
* define reasonable string and collection limits,
* use explicit optional fields,
* avoid untyped dictionaries where the structure is known,
* remain independent of Streamlit and LangChain-specific objects.

Do not use one universal model for unrelated stages.

## Testing strategy

Tests should focus on behavior and workflow safety.

### Unit tests

Cover:

* state transitions,
* routing functions,
* scope limits,
* retry limits,
* structured output validation,
* workspace path handling,
* command allowlists,
* task status updates.

### Integration tests

Cover:

* a minimal graph execution with mocked LLM responses,
* human approval pause and resume,
* failed build followed by one successful repair,
* maximum repair limit,
* creation of a separate game workspace,
* final approved result.

### LLM tests

Do not rely on live model calls in the default test suite.

Use fixtures or fake model implementations with deterministic responses.

Live model tests must be explicitly marked and excluded from normal test runs.

### Streamlit tests

Keep business logic outside Streamlit callbacks so it can be tested without running the UI.

The UI should render state and invoke application services. It should not contain workflow rules.

## Definition of done

A change is complete when:

* the requested behavior is implemented,
* architecture boundaries remain clear,
* relevant tests exist and pass,
* linting passes,
* type checking passes where configured,
* failure states are handled,
* no unrelated scope was added,
* documentation is updated when behavior or structure changes,
* the reviewer can verify the acceptance criteria.

## Prohibited shortcuts

Do not:

* implement all workflow logic inside `app.py`,
* place prompts directly throughout unrelated Python modules,
* use Streamlit session state as the main workflow state,
* let agents modify files outside their assigned workspace,
* allow unlimited retry loops,
* parse important outputs using fragile regular expressions,
* use free-form strings where a stable enum or model is appropriate,
* execute arbitrary commands generated by a model,
* create multiple coding agents before the sequential workflow works,
* add a database before persistence requirements justify it,
* over-engineer for multiple users during the MVP.

## Current development priority

Build the smallest complete vertical slice first:

1. initialize the project,
2. define domain models,
3. define graph state,
4. implement a minimal LangGraph workflow,
5. add one human approval checkpoint,
6. create a separate game workspace,
7. implement one deterministic coding path with mocked outputs,
8. add automated QA,
9. expose the workflow through Streamlit,
10. replace mocks with real model calls incrementally.

A working simple workflow is more valuable than a sophisticated incomplete architecture.
