from dataclasses import is_dataclass

from game_studio.health import HealthStatus, get_health_status


def test_health_status_contract_is_stable() -> None:
    assert is_dataclass(HealthStatus)

    status = get_health_status()

    assert isinstance(status.healthy, bool)
    assert isinstance(status.label, str)
    assert isinstance(status.message, str)


def test_health_status_is_healthy_for_initial_slice() -> None:
    status = get_health_status()

    assert status.healthy is True
    assert status.label
    assert status.message
