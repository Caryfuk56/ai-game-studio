import importlib

from game_studio.services.prompts import load_prompt


def test_application_package_imports() -> None:
    assert importlib.import_module("game_studio")


def test_health_module_imports() -> None:
    assert importlib.import_module("game_studio.health")


def test_llm_modules_import() -> None:
    assert importlib.import_module("game_studio.domain.llm")
    assert importlib.import_module("game_studio.config.llm")
    assert importlib.import_module("game_studio.services.llm")
    assert importlib.import_module("game_studio.ui.session")
    assert importlib.import_module("game_studio.ui.settings_page")


def test_project_workflow_modules_import() -> None:
    assert importlib.import_module("game_studio.config.project")
    assert importlib.import_module("game_studio.domain.project")
    assert importlib.import_module("game_studio.domain.capabilities")
    assert importlib.import_module("game_studio.domain.production_plan")
    assert importlib.import_module("game_studio.domain.settings")
    assert importlib.import_module("game_studio.validation.project")
    assert importlib.import_module("game_studio.validation.production_plan")
    assert importlib.import_module("game_studio.services.project_brief_creator")
    assert importlib.import_module("game_studio.services.brief_markdown")
    assert importlib.import_module("game_studio.services.git")
    assert importlib.import_module("game_studio.services.settings_storage")
    assert importlib.import_module("game_studio.services.project_navigation")
    assert importlib.import_module("game_studio.services.project_storage")
    assert importlib.import_module("game_studio.services.project_workflow")
    assert importlib.import_module("game_studio.ui.new_project_page")
    assert importlib.import_module("game_studio.ui.projects_page")
    assert importlib.import_module("game_studio.ui.project_workspace_page")


def test_streamlit_entry_point_imports_without_starting_server() -> None:
    assert importlib.import_module("app")
    assert importlib.import_module("game_studio.services.capability_registry")
    assert importlib.import_module("game_studio.services.messenger")
    assert importlib.import_module("game_studio.services.production_planner")
    assert importlib.import_module("game_studio.services.project_plan_reviewer")
    assert importlib.import_module("game_studio.services.production_planning_workflow")
    assert importlib.import_module("game_studio.graph.production_planning")


def test_visual_reference_prompts_are_loadable() -> None:
    assert load_prompt("visual_asset_requirement.md").strip()
    assert load_prompt("graphic_prompt_writer.md").strip()
    assert load_prompt("graphic_qa.md").strip()
