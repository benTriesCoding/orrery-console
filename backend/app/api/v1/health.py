"""GET /api/v1/health - is the service up? (NFR-OBS-02)

Public (no login needed) so Docker and monitoring can call it.
Reports the API, the database and the data provider. Returns 200 when every
check is ok or degraded, 503 when any check fails.
"""

from fastapi import APIRouter, Depends, Response, status

from app.core.config import APP_VERSION
from app.core.db import check_database
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.health import ComponentHealth, HealthReport, HealthStatus, overall_status

router = APIRouter(tags=["meta"])


async def _check_provider(provider: DispatchProvider) -> ComponentHealth:
    try:
        result = await provider.health()
    except Exception as exc:  # a broken provider must not break the health endpoint
        return ComponentHealth(status=HealthStatus.ERROR, detail=type(exc).__name__)
    return ComponentHealth(status=result.status, latency_ms=result.latency_ms, detail=result.detail)


@router.get(
    "/health",
    response_model=HealthReport,
    summary="Service health",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": HealthReport}},
)
async def get_health(
    response: Response, provider: DispatchProvider = Depends(get_provider)
) -> HealthReport:
    checks: dict[str, ComponentHealth] = {
        "api": ComponentHealth(status=HealthStatus.OK),
        "database": await check_database(),
        "provider": await _check_provider(provider),
    }
    report = HealthReport(
        status=overall_status(checks), version=APP_VERSION, provider=provider.name, checks=checks
    )
    if report.status == HealthStatus.ERROR:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report
