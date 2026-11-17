"""Health report returned by GET /api/v1/health (NFR-OBS-02)."""

from enum import StrEnum

from pydantic import BaseModel, Field


class HealthStatus(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    ERROR = "error"


class ComponentHealth(BaseModel):
    """Health of one part of the system (API, database, provider)."""

    status: HealthStatus
    latency_ms: float | None = Field(default=None, description="Time the check took")
    detail: str | None = Field(default=None, description="Short reason when not ok")


class HealthReport(BaseModel):
    """Overall health: the worst status of all checks."""

    status: HealthStatus
    version: str
    provider: str = Field(description="Active data provider, e.g. 'mock'")
    checks: dict[str, ComponentHealth]


def overall_status(checks: dict[str, ComponentHealth]) -> HealthStatus:
    """Return ERROR if any check failed, DEGRADED if any is degraded, else OK."""
    statuses = {check.status for check in checks.values()}
    if HealthStatus.ERROR in statuses:
        return HealthStatus.ERROR
    if HealthStatus.DEGRADED in statuses:
        return HealthStatus.DEGRADED
    return HealthStatus.OK
