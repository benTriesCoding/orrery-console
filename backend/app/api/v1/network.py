"""Stops (requirements 7.2, FR-MAP-05..09). Service areas: service_areas.py.

    GET   /stops          map.view    list: call_type, category, status, q (code or name),
                                      sort code | call_type | status
    GET   /stops/export   map.export  the same list as .xlsx (FR-MAP-08)
    GET   /stops/{id}     map.view
    POST  /stops          map.create  201 + the stored stop (FR-MAP-07: placed on the map)
    PATCH /stops/{id}     map.edit    only the fields sent change (moving sends lat and lng)

The live map draws them (FR-DASH-01/02) and the Stops page lists, places, moves and edits
them (FR-MAP-05..09). map.view is every role's (requirements 8.1); only administrators may
change and export. The network is shared by every operator in a region, so operator accounts
see all of it. Names: the console's languages, the region's own required (localized_names.py); a
direction label is optional. The code is unique in the region (code_taken) and the service
area one of the region's (unknown_area), both checked by the provider. Every real change is
audited as "stop" with the changed fields (a change of status alone is a status change).
Stops are never deleted: a stop no longer served is set to inactive (requirements 5.3).
"""

from http import HTTPStatus

from fastapi import APIRouter, Depends, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.api.localized_names import name_problem
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.config import SUPPORTED_LOCALES
from app.core.db import get_session
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import text, value_text
from app.export.xlsx import (
    Column,
    build_workbook,
    collect_rows,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.errors import ProviderValidationError
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction, StopCallType, StopCategory, StopStatus
from app.schemas.network import Stop, StopIn, StopUpdate
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit

router = APIRouter(tags=["network"])

STOP_SORT_FIELDS = ("code", "call_type", "status")
STOP_SEARCH_FIELDS = ("code", "name")


def _stop_query(
    query: Query,
    call_type: StopCallType | None,
    category: StopCategory | None,
    status: StopStatus | None,
) -> Query:
    return with_filters(query, call_type=call_type, category=category, status=status)


def _name_column(locale: str, language: str) -> Column[tuple[int, Stop]]:
    """The stop's name in one language, e.g. "Name (Korean)"; empty if it has none there."""
    return Column(
        "col.stop_name",
        lambda row: row[1].name.get(language, ""),
        width=24,
        header_params=(("language", text(locale, f"language.{language}")),),
    )


@router.get("/stops", response_model=Page[Stop], summary="Stops")
async def list_stops(
    call_type: StopCallType | None = None,
    category: StopCategory | None = None,
    status: StopStatus | None = None,
    query: Query = Depends(list_params(sort_fields=STOP_SORT_FIELDS, q_fields=STOP_SEARCH_FIELDS)),
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Stop]:
    """Default order: by code (DJ1, DJ2, ... DJ10). name searches every language."""
    return await provider.list_stops(scope, _stop_query(query, call_type, category, status))


@router.get(
    "/stops/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Stops as an Excel file",
)
async def export_stops(
    call_type: StopCallType | None = None,
    category: StopCategory | None = None,
    status: StopStatus | None = None,
    query: Query = Depends(list_params(sort_fields=STOP_SORT_FIELDS, q_fields=STOP_SEARCH_FIELDS)),
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered, sorted list (FR-MAP-05 columns) with the name in every language, the
    export's own language first, and the position."""
    stops = await collect_rows(
        lambda q: provider.list_stops(scope, q), _stop_query(query, call_type, category, status)
    )
    languages = sorted(SUPPORTED_LOCALES, key=lambda language: language != locale)
    columns: list[Column[tuple[int, Stop]]] = [
        Column("col.no", lambda row: row[0], width=6),
        Column("col.stop_code", lambda row: row[1].code, width=10),
        Column(
            "col.call_type",
            lambda row: value_text(locale, "stop_call_type", row[1].call_type),
            width=14,
        ),
        Column("col.category", lambda row: value_text(locale, "stop_category", row[1].category)),
        Column("col.status", lambda row: value_text(locale, "stop_status", row[1].status)),
        *(_name_column(locale, language) for language in languages),
        Column("col.lat", lambda row: row[1].lat, width=12),
        Column("col.lng", lambda row: row[1].lng, width=12),
    ]
    content = build_workbook(
        columns,
        list(enumerate(stops, start=1)),
        locale=locale,
        timezone=region.timezone,
        sheet_title="sheet.stops",
    )
    return xlsx_response(content, export_filename("stops", region.code, region.timezone))


@router.get("/stops/{stop_id}", response_model=Stop, summary="One stop")
async def get_stop(
    stop_id: str,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Stop:
    return await provider.get_stop(scope, stop_id)


def _check_stop(stop: StopIn, region: Region) -> None:
    problem = name_problem(stop.name, region) or name_problem(
        stop.direction_label or {}, region, "direction_label", required=False
    )
    if problem is not None:
        raise ProviderValidationError([problem])


async def _audit_stop(
    db: AsyncSession, user: CurrentUser, before: Stop | None, after: Stop
) -> None:
    """Audit a new stop, or the fields an edit changed (nothing changed: no entry)."""
    fields = set(StopIn.model_fields)
    new = after.model_dump(include=fields)
    old = before.model_dump(include=fields) if before is not None else None
    if old is not None:
        changed = {key for key in fields if old[key] != new[key]}
        if not changed:
            return
        action = AuditAction.STATUS_CHANGE if changed == {"status"} else AuditAction.UPDATE
    else:
        action = AuditAction.CREATE
    await write_audit(
        db,
        action=action,
        entity="stop",
        entity_id=after.id,
        actor_user_id=user.id,
        region_id=after.region_id,
        before=old,
        after=new,
    )
    await db.commit()


@router.post(
    "/stops", response_model=Stop, status_code=HTTPStatus.CREATED, summary="Register a stop"
)
async def create_stop(
    body: StopIn,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Stop:
    """A stop placed on the map; the running simulation uses it for new calls."""
    _check_stop(body, region)
    stop = await provider.upsert_stop(scope, body)
    await _audit_stop(db, user, None, stop)
    return stop


@router.patch("/stops/{stop_id}", response_model=Stop, summary="Edit or move a stop")
async def update_stop(
    stop_id: str,
    body: StopUpdate,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Stop:
    """Fields left out keep their value; the result is checked like a new stop. Sending
    direction_label null removes the label; service_area_id null leaves the stop outside
    any area."""
    before = await provider.get_stop(scope, stop_id)
    stored = before.model_dump(include=set(StopIn.model_fields))
    try:
        merged = StopIn.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    _check_stop(merged, region)
    after = await provider.upsert_stop(scope, merged, stop_id)
    await _audit_stop(db, user, before, after)
    return after
