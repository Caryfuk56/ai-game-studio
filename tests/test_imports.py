import importlib


def test_application_package_imports() -> None:
    assert importlib.import_module("game_studio")


def test_health_module_imports() -> None:
    assert importlib.import_module("game_studio.health")


def test_streamlit_entry_point_imports_without_starting_server() -> None:
    assert importlib.import_module("app")
