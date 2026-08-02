import importlib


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


def test_streamlit_entry_point_imports_without_starting_server() -> None:
    assert importlib.import_module("app")
