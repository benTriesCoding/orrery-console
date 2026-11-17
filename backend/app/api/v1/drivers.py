"""Fleet > Drivers (requirements 7.2, FR-FLEET-10..12).

    GET   /drivers           fleet.view    list: operator_id, is_active, q (name),
                                           sort name | registered_at
    GET   /drivers/export    fleet.export  the same list as .xlsx (FR-FLEET-12)
    GET   /drivers/{id}      fleet.view
    POST  /drivers           fleet.create  201 + the stored driver
    PATCH /drivers/{id}      fleet.edit    only the fields sent change; is_active false
                                           deactivates the driver (FR-FLEET-11)

Operator accounts see and change only their own operator's drivers (the provider answers
404 for the rest, D-033). Mobile numbers are masked unless the user has pii.reveal
(FR-FLEET-10, NFR-PRIV-02). Drivers are people, so audit entries hide their name and phone
(D-039); only real changes are audited.
"""

from http import HTTPStatus

from fastapi import APIRouter, Depends, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.db import get_session
from app.core.masking import mask_phone
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import text
from app.export.xlsx import (
    Column,
    build_workbook,
    collect_rows,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction
from app.schemas.fleet import Driver, DriverIn, DriverUpdate
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit

router = APIRouter(tags=["fleet"])

DRIVER_SORT_FIELDS = ("name", "registered_at")
DRIVER_SEARCH_FIELDS = ("name",)
# Drivers are private persons: their name is hidden in the audit log too (phone always is).
AUDIT_REDACT = ("name",)


def _shown(driver: Driver, user: CurrentUser) -> Driver:
    """The driver as this user may see it: mobile number masked without pii.reveal."""
    if user.can(Module.PII, Action.REVEAL):
        return driver
    return driver.model_copy(update={"phone": mask_phone(driver.phone)})


def _driver_query(query: Query, operator_id: str | None, is_active: bool | None) -> Query:
    return with_filters(query, operator_id=operator_id, is_active=is_active)


# ---------------------------------------------------------------- reads


@router.get("/drivers", response_model=Page[Driver], summary="Drivers")
async def list_drivers(
    operator_id: str | None = None,
    is_active: bool | None = None,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    query: Query = Depends(
        list_params(sort_fields=DRIVER_SORT_FIELDS, q_fields=DRIVER_SEARCH_FIELDS)
    ),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Driver]:
    """By name; q searches the name. Operator accounts get only their own drivers."""
    page = await provider.list_drivers(scope, _driver_query(query, operator_id, is_active))
    return page.model_copy(update={"items": [_shown(item, user) for item in page.items]})


@router.get(
    "/drivers/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Drivers as an Excel file",
)
async def export_drivers(
    operator_id: str | None = None,
    is_active: bool | None = None,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=DRIVER_SORT_FIELDS, q_fields=DRIVER_SEARCH_FIELDS)
    ),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered, sorted list (FR-FLEET-10 columns); mobile numbers masked without
    pii.reveal."""
    drivers = await collect_rows(
        lambda q: provider.list_drivers(scope, q), _driver_query(query, operator_id, is_active)
    )
    operators = await collect_rows(lambda q: provider.list_operators(scope, q), Query())
    vehicles = await collect_rows(lambda q: provider.list_vehicles(scope, q), Query())
    operator_names = {operator.id: operator.name for operator in operators}
    vehicle_names = {vehicle.id: vehicle.display_name for vehicle in vehicles}
    columns: list[Column[tuple[int, Driver]]] = [
        Column("col.no", lambda row: row[0], width=6),
        Column("col.operator", lambda row: operator_names.get(row[1].operator_id, ""), width=20),
        Column("col.driver_name", lambda row: row[1].name, width=14),
        Column("col.mobile", lambda row: row[1].phone, pii="phone", width=16),
        Column(
            "col.default_vehicle",
            lambda row: vehicle_names.get(row[1].default_vehicle_id or "", ""),
            width=12,
        ),
        Column(
            "col.status",
            lambda row: text(locale, "active.true" if row[1].is_active else "active.false"),
            width=10,
        ),
        Column("col.registered_at", lambda row: row[1].registered_at, width=18),
    ]
    content = build_workbook(
        columns,
        list(enumerate(drivers, start=1)),
        locale=locale,
        timezone=region.timezone,
        reveal_pii=user.can(Module.PII, Action.REVEAL),
        sheet_title="sheet.drivers",
    )
    return xlsx_response(content, export_filename("drivers", region.code, region.timezone))


@router.get("/drivers/{driver_id}", response_model=Driver, summary="One driver")
async def get_driver(
    driver_id: str,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Driver:
    return _shown(await provider.get_driver(scope, driver_id), user)


# ---------------------------------------------------------------- writes


@router.post(
    "/drivers",
    response_model=Driver,
    status_code=HTTPStatus.CREATED,
    summary="Register a driver",
)
async def create_driver(
    body: DriverIn,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Driver:
    """Operator accounts register drivers for their own operator only."""
    driver = await provider.upsert_driver(scope, body)
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity="driver",
        entity_id=driver.id,
        actor_user_id=user.id,
        region_id=driver.region_id,
        after=driver.model_dump(),
        redact=AUDIT_REDACT,
    )
    await db.commit()
    return _shown(driver, user)


@router.patch("/drivers/{driver_id}", response_model=Driver, summary="Edit a driver")
async def update_driver(
    driver_id: str,
    body: DriverUpdate,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Driver:
    """Fields left out keep their value; the result is checked like a new driver."""
    before = await provider.get_driver(scope, driver_id)
    stored = before.model_dump(include=set(DriverIn.model_fields))
    try:
        merged = DriverIn.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    after = await provider.upsert_driver(scope, merged, driver_id)
    old, new = before.model_dump(), after.model_dump()
    ignored = {"created_at", "updated_at"}
    if {k: v for k, v in old.items() if k not in ignored} != {
        k: v for k, v in new.items() if k not in ignored
    }:
        action = AuditAction.STATUS_CHANGE if old["is_active"] != new["is_active"] else None
        await write_audit(
            db,
            action=action or AuditAction.UPDATE,
            entity="driver",
            entity_id=after.id,
            actor_user_id=user.id,
            region_id=after.region_id,
            before=old,
            after=new,
            redact=AUDIT_REDACT,
        )
        await db.commit()
    return _shown(after, user)
