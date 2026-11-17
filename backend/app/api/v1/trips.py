"""Trip history: the list (GET /trips, /trips/export; FR-OPS-10..14) and the map replay of one
vehicle (GET /trips/replay; FR-OPS-05..08).

A trip is one vehicle leg from one stop to the next (D-064). Each row carries the
vehicle, operator and driver names and the public IDs of the riders on board, so the
table and the Excel file need nothing else (FR-OPS-11).

    GET /trips         operations.view    operator_id, vehicle_id, date_from/date_to,
                                          q + q_field (all | stop | passenger | driver),
                                          sort started_at | distance_m; newest first
    GET /trips/export  operations.export  the same rows as .xlsx (FR-OPS-14)
    GET /trips/replay  operations.view    vehicle_id, date + start_time (region-local) and
                                          minutes: the vehicle's path, trips and stop events

Without dates the whole history is listed; the Trip history page asks for today by
default (FR-OPS-12). Operator accounts see only their own operator's trips.

The replay window is given in the region's own time, like the list's dates (a date, a start
time and a length in minutes), so the browser needs no timezone rules; the response carries
the window as UTC timestamps.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response
from fastapi import Query as Param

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
from app.core.permissions import Action, CurrentUser, Module
from app.core.units import metres_to
from app.export.labels import stop_label, text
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
from app.schemas.operations import Trip, TripReplay
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region

router = APIRouter(tags=["operations"])

TRIP_SORT_FIELDS = ("started_at", "distance_m")
TRIP_SEARCH_FIELDS = ("stop", "passenger", "driver")
REPLAY_MAX_MINUTES = 24 * 60


def _trip_query(
    query: Query,
    dates: DateRange,
    region: Region,
    operator_id: str | None,
    vehicle_id: str | None,
) -> Query:
    filtered = with_filters(query, operator_id=operator_id, vehicle_id=vehicle_id)
    return with_period(filtered, dates, region)


@router.get("/trips", response_model=Page[Trip], summary="Trip history")
async def list_trips(
    operator_id: str | None = None,
    vehicle_id: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(list_params(sort_fields=TRIP_SORT_FIELDS, q_fields=TRIP_SEARCH_FIELDS)),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Trip]:
    """Newest first. q searches stop names and codes, passenger IDs and driver names."""
    trip_query = _trip_query(query, dates, region, operator_id, vehicle_id)
    return await provider.list_trips(scope, trip_query)


@router.get(
    "/trips/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Trip history as an Excel file",
)
async def export_trips(
    operator_id: str | None = None,
    vehicle_id: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(list_params(sort_fields=TRIP_SORT_FIELDS, q_fields=TRIP_SEARCH_FIELDS)),
    dates: DateRange = Depends(date_range_params),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered rows (at most 50,000) with localized headers and stop names."""
    trip_query = _trip_query(query, dates, region, operator_id, vehicle_id)
    trips = await collect_rows(lambda q: provider.list_trips(scope, q), trip_query)
    stops = await collect_rows(lambda q: provider.list_stops(scope, q), Query())
    names = {stop.id: stop_label(stop, locale, region.default_locale) for stop in stops}
    unit = region.distance_unit
    columns: list[Column[tuple[int, Trip]]] = [
        Column("col.no", lambda row: row[0], width=7),
        Column("col.vehicle", lambda row: row[1].vehicle_name, width=10),
        Column("col.date", lambda row: _local(row[1], region).date(), width=12),
        Column("col.operator", lambda row: row[1].operator_name, width=20),
        Column("col.driver", lambda row: row[1].driver_name, width=14),
        Column("col.started_at", lambda row: row[1].started_at, width=18),
        Column("col.ended_at", lambda row: row[1].ended_at, width=18),
        Column(
            "col.distance",
            lambda row: round(metres_to(row[1].distance_m, unit), 2),
            header_params=(("unit", text(locale, f"distance_unit.{unit.value}")),),
            width=12,
        ),
        Column("col.from_stop", lambda row: names.get(row[1].from_stop_id, ""), width=28),
        Column("col.to_stop", lambda row: names.get(row[1].to_stop_id, ""), width=28),
        Column("col.passenger_ids", lambda row: ", ".join(row[1].passenger_ids), width=28),
    ]
    content = build_workbook(
        columns,
        list(enumerate(trips, start=1)),
        locale=locale,
        timezone=region.timezone,
        reveal_pii=user.can(Module.PII, Action.REVEAL),
        sheet_title="sheet.trips",
    )
    return xlsx_response(content, export_filename("trips", region.code, region.timezone))


@router.get("/trips/replay", response_model=TripReplay, summary="A vehicle's trips on the map")
async def trip_replay(
    vehicle_id: str,
    day: date = Param(alias="date", description="Day in the region, YYYY-MM-DD"),
    start_time: time = Param(description="Start of the window in the region, HH:MM"),
    minutes: int = Param(
        default=30, ge=1, le=REPLAY_MAX_MINUTES, description="Length of the window"
    ),
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
) -> TripReplay:
    """The vehicle's path, trips (with labels) and stop events in the window (FR-OPS-05..08).

    Another operator's vehicle is not found for operator accounts (404).
    """
    local = datetime.combine(day, start_time.replace(tzinfo=None), ZoneInfo(region.timezone))
    start = local.astimezone(UTC)
    return await provider.get_trip_replay(
        scope, vehicle_id, start, start + timedelta(minutes=minutes)
    )


def _local(trip: Trip, region: Region) -> datetime:
    """When the trip started, in the region's own time."""
    return trip.started_at.astimezone(ZoneInfo(region.timezone))
