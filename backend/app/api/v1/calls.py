"""Customer center > Calls (dispatch registration) (FR-CS-01..03; requirements 8.1: admin V E X,
region V, counselor V E; operator none).

    GET  /calls               customer_center.view    stage (in_progress | reserved |
                                                      completed), booking_type, channel,
                                                      operator_id, vehicle_id, date_from/date_to
                                                      (requested), q + q_field (passenger |
                                                      nickname | phone | vehicle); newest first
    GET  /calls/export        customer_center.export  the same list as .xlsx
    POST /calls/estimate      customer_center.create  the vehicle and wait dispatch would give
                                                      the call now, before confirming
    POST /calls               customer_center.create  register a call (201; channel phone or
                                                      staff)
    POST /calls/{id}/cancel   customer_center.edit    cancel with a reason (and a note for
                                                      "other") while the rider is not on board

A registered call is dispatched by the running simulation like any other (a staff call is
never drawn a rider cancellation or no-show) and shows on the live dashboard. Registering
and cancelling are audited. The same API serves a script outside the browser
(scripts/register_call.py), which logs in like the browser does.
"""

from http import HTTPStatus

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import (
    DateRange,
    current_region,
    date_range_params,
    list_params,
    with_filters,
    with_period,
)
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.db import get_session
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import stop_label, value_text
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
from app.schemas.enums import AuditAction, BookingType, CallChannel
from app.schemas.operations import Call, CallCancelIn, CallEstimate, CallIn, CancelReason
from app.schemas.problem import FieldError
from app.schemas.query import Actor, Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit

router = APIRouter(tags=["customer center"])

CALL_SEARCH_FIELDS = ("passenger", "nickname", "phone", "vehicle")
CALL_SORT_FIELDS = ("requested_at",)
STAGES = ("in_progress", "reserved", "completed")


def _call_query(
    query: Query,
    dates: DateRange,
    region: Region,
    stage: str | None,
    booking_type: BookingType | None,
    channel: CallChannel | None,
    operator_id: str | None,
    vehicle_id: str | None,
) -> Query:
    if stage is not None and stage not in STAGES:
        raise ProviderValidationError(
            [FieldError(field="stage", message="Unknown tab", code="enum")]
        )
    filtered = with_filters(
        query,
        stage=stage,
        booking_type=booking_type,
        channel=channel,
        operator_id=operator_id,
        vehicle_id=vehicle_id,
    )
    return with_period(filtered, dates, region)


@router.get("/calls", response_model=Page[Call], summary="Calls")
async def list_calls(
    stage: str | None = None,
    booking_type: BookingType | None = None,
    channel: CallChannel | None = None,
    operator_id: str | None = None,
    vehicle_id: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(list_params(sort_fields=CALL_SORT_FIELDS, q_fields=CALL_SEARCH_FIELDS)),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Call]:
    """Newest first, with the rider's ID, nickname and phone last 4 and the vehicle."""
    call_query = _call_query(
        query, dates, region, stage, booking_type, channel, operator_id, vehicle_id
    )
    return await provider.list_calls(scope, call_query)


@router.get(
    "/calls/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Calls as an Excel file",
)
async def export_calls(
    stage: str | None = None,
    booking_type: BookingType | None = None,
    channel: CallChannel | None = None,
    operator_id: str | None = None,
    vehicle_id: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(list_params(sort_fields=CALL_SORT_FIELDS, q_fields=CALL_SEARCH_FIELDS)),
    dates: DateRange = Depends(date_range_params),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The FR-CS-01 columns; only the last 4 digits of the rider's phone."""
    call_query = _call_query(
        query, dates, region, stage, booking_type, channel, operator_id, vehicle_id
    )
    calls = await collect_rows(lambda q: provider.list_calls(scope, q), call_query)
    stops = await collect_rows(lambda q: provider.list_stops(scope, q), Query())
    names = {stop.id: stop_label(stop, locale, region.default_locale) for stop in stops}
    columns: list[Column[tuple[int, Call]]] = [
        Column("col.no", lambda row: row[0], width=7),
        Column("col.requested_at", lambda row: row[1].requested_at, width=18),
        Column(
            "col.booking_type",
            lambda row: value_text(locale, "booking_type", row[1].booking_type),
            width=10,
        ),
        Column("col.reserved_for", lambda row: row[1].reserved_for, width=18),
        Column("col.nickname", lambda row: row[1].passenger_nickname, width=16),
        Column("col.passenger_id", lambda row: row[1].passenger_public_id, width=12),
        Column("col.phone_last4", lambda row: row[1].passenger_phone_last4, width=10),
        Column(
            "col.status", lambda row: value_text(locale, "call_status", row[1].status), width=14
        ),
        Column("col.plate_number", lambda row: row[1].vehicle_plate, width=12),
        Column("col.vehicle", lambda row: row[1].vehicle_name, width=10),
        Column("col.pickup_stop", lambda row: names.get(row[1].pickup_stop_id, ""), width=26),
        Column("col.dropoff_stop", lambda row: names.get(row[1].dropoff_stop_id, ""), width=26),
        Column("col.picked_up_at", lambda row: row[1].picked_up_at, width=18),
        Column("col.dropped_off_at", lambda row: row[1].dropped_off_at, width=18),
        Column(
            "col.channel", lambda row: value_text(locale, "call_channel", row[1].channel), width=8
        ),
    ]
    content = build_workbook(
        columns,
        list(enumerate(calls, start=1)),
        locale=locale,
        timezone=region.timezone,
        sheet_title="sheet.calls",
    )
    return xlsx_response(content, export_filename("calls", region.code, region.timezone))


@router.post("/calls/estimate", response_model=CallEstimate, summary="Estimate a call")
async def estimate_call(
    body: CallIn,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> CallEstimate:
    """Checks the call like a registration and returns the expected wait; stores nothing."""
    return await provider.estimate_call(scope, body)


@router.post(
    "/calls",
    response_model=Call,
    status_code=HTTPStatus.CREATED,
    summary="Register a call",
)
async def create_call(
    body: CallIn,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Call:
    call = await provider.create_call(scope, body, Actor(user_id=user.id, role=user.role))
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity="call",
        entity_id=call.id,
        actor_user_id=user.id,
        region_id=call.region_id,
        after=body.model_dump(),
    )
    await db.commit()
    return call


@router.post("/calls/{call_id}/cancel", response_model=Call, summary="Cancel a call")
async def cancel_call(
    call_id: str,
    body: CallCancelIn,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Call:
    """Stored reason: the code, or "other: <note>" (the note is required for "other")."""
    note = (body.note or "").strip()
    if body.reason == CancelReason.OTHER and not note:
        raise ProviderValidationError([FieldError(field="note", message="Say why", code="missing")])
    reason = body.reason.value
    if body.reason == CancelReason.OTHER:
        reason = f"{reason}: {note}"
    call = await provider.cancel_call(
        scope, call_id, reason, Actor(user_id=user.id, role=user.role)
    )
    await write_audit(
        db,
        action=AuditAction.STATUS_CHANGE,
        entity="call",
        entity_id=call.id,
        actor_user_id=user.id,
        region_id=call.region_id,
        after={"status": call.status, "cancel_reason": call.cancel_reason},
    )
    await db.commit()
    return call
