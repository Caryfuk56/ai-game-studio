"""Application health-check logic."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HealthStatus:
    """Serializable health status for UI or future service adapters."""

    healthy: bool
    label: str
    message: str


def get_health_status() -> HealthStatus:
    """Return the current application health status."""
    return HealthStatus(
        healthy=True,
        label="Healthy",
        message="Agent Game Studio is ready.",
    )
