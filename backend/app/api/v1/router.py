"""Collects every v1 router. main.py mounts this under /api/v1."""

from typing import Any

from fastapi import APIRouter

from app.api.v1 import (
    account_permissions,
    accounts,
    app_versions,
    auth,
    calls,
    content,
    drivers,
    favorites,
    fleet,
    health,
    inquiries,
    live,
    meta,
    network,
    operators,
    passengers,
    regions,
    rules,
    scheduled_changes,
    schedules,
    service_areas,
    stats,
    suspensions,
    trips,
)
from app.schemas.problem import Problem

# Documents the shared error body for every endpoint (the generated frontend
# client gets a typed Problem). 422 replaces FastAPI's default validation schema.
_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": Problem, "description": "Validation failed (application/problem+json)"},
    "default": {"model": Problem, "description": "Error (application/problem+json, RFC 9457)"},
}

api_router = APIRouter(responses=_ERROR_RESPONSES)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(favorites.router)
api_router.include_router(meta.router)
api_router.include_router(regions.router)
api_router.include_router(live.router)
api_router.include_router(network.router)
api_router.include_router(service_areas.router)
api_router.include_router(stats.router)
api_router.include_router(operators.router)
api_router.include_router(fleet.router)
api_router.include_router(drivers.router)
api_router.include_router(trips.router)
api_router.include_router(schedules.router)
api_router.include_router(rules.router)
api_router.include_router(passengers.router)
api_router.include_router(calls.router)
api_router.include_router(inquiries.router)
api_router.include_router(accounts.router)
api_router.include_router(account_permissions.router)
api_router.include_router(content.router)
api_router.include_router(app_versions.router)
api_router.include_router(scheduled_changes.router)
api_router.include_router(suspensions.router)
