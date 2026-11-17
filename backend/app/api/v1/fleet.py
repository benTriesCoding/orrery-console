"""Fleet: the Vehicles endpoints (requirements 7.2, FR-FLEET-01..06). Operators: operators.py.

    GET   /vehicles                  fleet.view    list: operator_id, status, q, sort, paging
    GET   /vehicles/export           fleet.export  the same list as .xlsx (FR-FLEET-05)
    GET   /vehicles/{id}             fleet.view
    POST  /vehicles                  fleet.create  201 + the stored vehicle
    PATCH /vehicles/{id}             fleet.edit    only the fields sent change
    POST  /vehicles/{id}/status      fleet.edit    active / maintenance / inactive

Operator accounts see and change only their own operator's vehicles (the provider
answers 404 for the rest, D-033). Every write adds an audit entry (D-039).
"""

from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Depends, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.core.db import get_session
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import value_text
from app.export.xlsx import (
    XLSX_MEDIA_TYPE,
    Column,
    build_workbook,
    collect_rows,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction, VehicleStatus
from app.schemas.fleet import Vehicle, VehicleIn, VehicleStatusIn, VehicleUpdate
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit

router = APIRouter(tags=["fleet"])

VEHICLE_SORT_FIELDS = (
    "display_name",
    "plate_number",
    "model_year",
    "capacity",
    "status",
    "registered_at",
)
VEHICLE_SEARCH_FIELDS = ("display_name", "plate_number")
# Documents the .xlsx download in OpenAPI (the generated client then reads it as a file).
XLSX_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {XLSX_MEDIA_TYPE: {}}, "description": "Excel file"}
}


# ---------------------------------------------------------------- vehicles: reads


def _vehicle_query(
    query: Query, operator_id: str | None, vehicle_status: VehicleStatus | None
) -> Query:
    return with_filters(query, operator_id=operator_id, status=vehicle_status)


@router.get("/vehicles", response_model=Page[Vehicle], summary="Vehicles")
async def list_vehicles(
    operator_id: str | None = None,
    status: VehicleStatus | None = None,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    query: Query = Depends(
        list_params(sort_fields=VEHICLE_SORT_FIELDS, q_fields=VEHICLE_SEARCH_FIELDS)
    ),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Vehicle]:
    """Default order: display name. q searches the name and the plate number."""
    return await provider.list_vehicles(scope, _vehicle_query(query, operator_id, status))


@router.get(
    "/vehicles/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Vehicles as an Excel file",
)
async def export_vehicles(
    operator_id: str | None = None,
    status: VehicleStatus | None = None,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=VEHICLE_SORT_FIELDS, q_fields=VEHICLE_SEARCH_FIELDS)
    ),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered, sorted list (every page, at most 50,000 rows) with localized headers."""
    vehicles = await collect_rows(
        lambda q: provider.list_vehicles(scope, q), _vehicle_query(query, operator_id, status)
    )
    operators = await collect_rows(lambda q: provider.list_operators(scope, q), Query())
    names = {operator.id: operator.name for operator in operators}
    columns: list[Column[tuple[int, Vehicle]]] = [
        Column("col.no", lambda row: row[0], width=6),
        Column("col.vehicle_name", lambda row: row[1].display_name, width=12),
        Column("col.operator", lambda row: names.get(row[1].operator_id, ""), width=20),
        Column("col.plate_number", lambda row: row[1].plate_number, width=14),
        Column("col.model", lambda row: row[1].model, width=26),
        Column("col.model_year", lambda row: row[1].model_year, width=10),
        Column("col.capacity", lambda row: row[1].capacity, width=12),
        Column("col.wheelchair_spaces", lambda row: row[1].wheelchair_spaces, width=12),
        Column("col.fuel_type", lambda row: value_text(locale, "fuel_type", row[1].fuel_type)),
        Column("col.fuel_efficiency", lambda row: row[1].fuel_efficiency, width=12),
        Column(
            "col.fuel_efficiency_unit",
            lambda row: value_text(locale, "fuel_efficiency_unit", row[1].fuel_efficiency_unit),
            width=12,
        ),
        Column("col.status", lambda row: value_text(locale, "vehicle_status", row[1].status)),
        Column("col.registered_at", lambda row: row[1].registered_at, width=18),
    ]
    content = build_workbook(
        columns,
        list(enumerate(vehicles, start=1)),
        locale=locale,
        timezone=region.timezone,
        reveal_pii=user.can(Module.PII, Action.REVEAL),
        sheet_title="sheet.vehicles",
    )
    return xlsx_response(content, export_filename("vehicles", region.code, region.timezone))


@router.get("/vehicles/{vehicle_id}", response_model=Vehicle, summary="One vehicle")
async def get_vehicle(
    vehicle_id: str,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Vehicle:
    return await provider.get_vehicle(scope, vehicle_id)


# ---------------------------------------------------------------- vehicles: writes


@router.post(
    "/vehicles",
    response_model=Vehicle,
    status_code=HTTPStatus.CREATED,
    summary="Register a vehicle",
)
async def create_vehicle(
    body: VehicleIn,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Vehicle:
    """New vehicles are active, so they join the live map (FR-FLEET-04)."""
    vehicle = await provider.upsert_vehicle(scope, body)
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity="vehicle",
        entity_id=vehicle.id,
        actor_user_id=user.id,
        region_id=vehicle.region_id,
        after=vehicle.model_dump(),
    )
    await db.commit()
    return vehicle


@router.patch("/vehicles/{vehicle_id}", response_model=Vehicle, summary="Edit a vehicle")
async def update_vehicle(
    vehicle_id: str,
    body: VehicleUpdate,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Vehicle:
    """Fields left out keep their value; the result is checked like a new vehicle."""
    before = await provider.get_vehicle(scope, vehicle_id)
    stored = before.model_dump(include=set(VehicleIn.model_fields))
    try:
        merged = VehicleIn.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    after = await provider.upsert_vehicle(scope, merged, vehicle_id)
    await _audit_change(db, user, AuditAction.UPDATE, before, after)
    return after


@router.post(
    "/vehicles/{vehicle_id}/status", response_model=Vehicle, summary="Change a vehicle's status"
)
async def set_vehicle_status(
    vehicle_id: str,
    body: VehicleStatusIn,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Vehicle:
    """Maintenance and inactive vehicles leave the live map; active ones return (FR-FLEET-04)."""
    before = await provider.get_vehicle(scope, vehicle_id)
    after = await provider.set_vehicle_status(scope, vehicle_id, body.status)
    await _audit_change(db, user, AuditAction.STATUS_CHANGE, before, after)
    return after


async def _audit_change(
    db: AsyncSession, user: CurrentUser, action: AuditAction, before: Vehicle, after: Vehicle
) -> None:
    """Audit an update or status change, only if something actually changed."""
    old, new = before.model_dump(), after.model_dump()
    ignored = {"created_at", "updated_at"}
    if {k: v for k, v in old.items() if k not in ignored} == {
        k: v for k, v in new.items() if k not in ignored
    }:
        return
    await write_audit(
        db,
        action=action,
        entity="vehicle",
        entity_id=after.id,
        actor_user_id=user.id,
        region_id=after.region_id,
        before=old,
        after=new,
    )
    await db.commit()
