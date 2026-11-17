"""KPI calculations for MockProvider (requirements 6.3).

KPIs are computed by the provider, so a dispatch system's own definitions can replace
these later.
For the period [start, end):

- calls, completed trips, riders served, cancellations, no-shows: calls requested in
  the period, by their status (riders served = sum of party sizes of completed calls);
- distance driven: sum of distance over trips that started in the period;
- average wait: mean of picked_up_at - (reserved_for or requested_at), completed calls;
- expected wait of cancelled calls: mean est_wait_s of cancelled calls that had one;
- detour rate (distance): mean of (distance of the trips that carried the call /
  direct distance from pickup to drop-off - 1), completed calls, in %; the direct distance
  is the fastest road path's length where the region has roads (D-191), else the
  straight line;
- detour rate (time): mean of (time on board / direct travel time - 1), in %; the
  direct travel time is the direct distance at the call's own average trip speed, so
  stops and waiting on the way count as detour;
- occupancy: rider-hours (party size x time on board) / in-service vehicle-hours from
  the schedule, breaks excluded, counted up to now for a period still running;
- pooling ratio: share of completed calls that rode at least one trip together with
  another call.

Operator accounts only see their own fleet: calls their vehicles served, their trips,
their vehicles' service hours. Values that cannot be computed (no completed calls,
no service hours) are null.

The Statistics charts (FR-STAT-04, compute_charts) count the same calls: by outcome,
pooled or solo (as the pooling ratio), by hour of the day and by day, in the region's
time zone.
"""

from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from statistics import fmean
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.providers.mock.models import CallRow, RegionRow, StopRow, TripCallRow, TripRow, VehicleRow
from app.providers.mock.seed import roads_for_region
from app.providers.mock.world_loader import blocks_by_vehicle
from app.schemas.enums import CallOutcome
from app.schemas.query import RegionScope
from app.schemas.stats import DayCount, HourCount, KpiSet, OutcomeCount, StatsCharts
from simulator.geo import LatLng, distance_m
from simulator.roads import RoadNetwork, RoadRouter
from simulator.schedule import VehicleSchedule

CANCELLED = ("cancelled_rider", "cancelled_system")


async def _own_vehicles(
    session: AsyncSession, region: RegionRow, scope: RegionScope
) -> list[str] | None:
    """The operator's vehicles when the scope is limited to one operator, else None (all)."""
    if scope.operator_id is None:
        return None
    return list(
        (
            await session.scalars(
                select(VehicleRow.id).where(
                    VehicleRow.region_id == region.id,
                    VehicleRow.operator_id == scope.operator_id,
                )
            )
        ).all()
    )


async def _calls(
    session: AsyncSession,
    region: RegionRow,
    own_vehicles: list[str] | None,
    start: datetime,
    end: datetime,
) -> list[CallRow]:
    """Calls created in [start, end); for one operator, the calls its vehicles served."""
    query = select(CallRow).where(
        CallRow.region_id == region.id, CallRow.requested_at >= start, CallRow.requested_at < end
    )
    if own_vehicles is not None:
        query = query.where(CallRow.vehicle_id.in_(own_vehicles))
    return list((await session.scalars(query)).all())


async def compute_kpis(
    session: AsyncSession,
    region: RegionRow,
    scope: RegionScope,
    start: datetime,
    end: datetime,
    now: datetime,
) -> KpiSet:
    own_vehicles = await _own_vehicles(session, region, scope)
    calls = await _calls(session, region, own_vehicles, start, end)
    trips_query = select(func.coalesce(func.sum(TripRow.distance_m), 0)).where(
        TripRow.region_id == region.id, TripRow.started_at >= start, TripRow.started_at < end
    )
    if own_vehicles is not None:
        trips_query = trips_query.where(TripRow.operator_id == scope.operator_id)
    distance = int(await session.scalar(trips_query) or 0)

    completed = [call for call in calls if call.status == "completed"]
    cancelled = [call for call in calls if call.status in CANCELLED]
    waits = [
        (call.picked_up_at - (call.reserved_for or call.requested_at)).total_seconds()
        for call in completed
        if call.picked_up_at is not None
    ]
    expected = [float(call.est_wait_s) for call in cancelled if call.est_wait_s is not None]

    detour_distance, detour_time, pooled = await _rides(session, region, completed)
    rider_seconds = sum(
        call.party_size * (call.dropped_off_at - call.picked_up_at).total_seconds()
        for call in completed
        if call.picked_up_at is not None and call.dropped_off_at is not None
    )
    service_seconds = await _service_seconds(session, region, own_vehicles, start, min(end, now))

    return KpiSet(
        region_id=region.id,
        period_start=start,
        period_end=end,
        calls=len(calls),
        completed_trips=len(completed),
        riders_served=sum(call.party_size for call in completed),
        cancellations=len(cancelled),
        no_shows=sum(1 for call in calls if call.status == "no_show"),
        distance_m=distance,
        avg_wait_s=_mean(waits),
        avg_expected_wait_cancelled_s=_mean(expected),
        detour_rate_distance_pct=_percent(detour_distance),
        detour_rate_time_pct=_percent(detour_time),
        occupancy=round(rider_seconds / service_seconds, 4) if service_seconds > 0 else None,
        pooling_ratio=round(len(pooled) / len(completed), 4) if completed else None,
    )


async def compute_charts(
    session: AsyncSession,
    region: RegionRow,
    scope: RegionScope,
    start: datetime,
    end: datetime,
) -> StatsCharts:
    """The Statistics charts for [start, end) over the same calls as compute_kpis."""
    own_vehicles = await _own_vehicles(session, region, scope)
    calls = await _calls(session, region, own_vehicles, start, end)
    completed = [call for call in calls if call.status == CallOutcome.COMPLETED]
    _, _, pooled = await _rides(session, region, completed)

    ended = {outcome.value for outcome in CallOutcome} - {CallOutcome.OPEN.value}
    outcomes = Counter(
        call.status if call.status in ended else CallOutcome.OPEN.value for call in calls
    )
    zone = ZoneInfo(region.timezone)
    local = [call.requested_at.astimezone(zone) for call in calls]
    hours = Counter(moment.hour for moment in local)
    per_day = Counter(moment.date() for moment in local)
    done_per_day = Counter(
        moment.date()
        for moment, call in zip(local, calls, strict=True)
        if call.status == CallOutcome.COMPLETED
    )
    return StatsCharts(
        region_id=region.id,
        period_start=start,
        period_end=end,
        outcomes=[
            OutcomeCount(outcome=outcome, calls=outcomes[outcome.value]) for outcome in CallOutcome
        ],
        pooled=len(pooled),
        solo=len(completed) - len(pooled),
        by_hour=[HourCount(hour=hour, calls=hours[hour]) for hour in range(24)],
        daily=[
            DayCount(day=day, calls=per_day[day], completed=done_per_day[day])
            for day in _days(start, end, zone)
        ],
    )


def _days(start: datetime, end: datetime, zone: ZoneInfo) -> list[date]:
    """Every calendar day in the zone that [start, end) touches, in order."""
    first = start.astimezone(zone).date()
    last = (end - timedelta(microseconds=1)).astimezone(zone).date()
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


_ROUTERS: dict[int, tuple[RoadNetwork, RoadRouter]] = {}  # by network, kept for the process


def _direct_distance(region: RegionRow) -> Callable[[LatLng, LatLng], float]:
    """How far it is from one stop to another by the direct path: along the region's roads
    (as the simulation drives, unless SIM_ROADS=false), else in a straight line."""
    settings = get_settings()
    network = roads_for_region(settings.seed_dir, region.code) if settings.sim_roads else None
    if network is None:
        return distance_m
    found = _ROUTERS.get(id(network))
    if found is None or found[0] is not network:
        found = (network, RoadRouter(network))
        _ROUTERS[id(network)] = found
    router = found[1]
    return lambda start, end: router.leg(start, end).distance_m


async def _rides(
    session: AsyncSession, region: RegionRow, completed: list[CallRow]
) -> tuple[list[float], list[float], set[str]]:
    """Per completed call: distance detour, time detour; and the calls that were pooled."""
    if not completed:
        return [], [], set()
    region_id = region.id
    direct_distance = _direct_distance(region)
    call_ids = [call.id for call in completed]
    links = (
        await session.execute(
            select(
                TripCallRow.call_id,
                TripRow.id,
                TripRow.distance_m,
                TripRow.started_at,
                TripRow.ended_at,
            )
            .join(TripRow, TripRow.id == TripCallRow.trip_id)
            .where(TripCallRow.call_id.in_(call_ids))
        )
    ).all()
    trips_of: dict[str, list[tuple[str, int, float]]] = defaultdict(list)
    for call_id, trip_id, meters, started, ended in links:
        trips_of[call_id].append((trip_id, meters, (ended - started).total_seconds()))

    ridden_trips = {trip for rides in trips_of.values() for trip, _, _ in rides}
    shared_trips = set(
        (
            await session.scalars(
                select(TripCallRow.trip_id)
                .where(TripCallRow.trip_id.in_(ridden_trips))
                .group_by(TripCallRow.trip_id)
                .having(func.count() >= 2)
            )
        ).all()
    )
    stops = {
        row.id: LatLng(row.lat, row.lng)
        for row in (await session.scalars(select(StopRow).where(StopRow.region_id == region_id)))
    }

    detour_distance: list[float] = []
    detour_time: list[float] = []
    pooled: set[str] = set()
    for call in completed:
        rides = trips_of.get(call.id, [])
        if any(trip in shared_trips for trip, _, _ in rides):
            pooled.add(call.id)
        direct = direct_distance(stops[call.pickup_stop_id], stops[call.dropoff_stop_id])
        ridden = sum(meters for _, meters, _ in rides)
        driving = sum(seconds for _, _, seconds in rides)
        if direct <= 0 or ridden <= 0 or driving <= 0:
            continue
        detour_distance.append(ridden / direct - 1)
        if call.picked_up_at is not None and call.dropped_off_at is not None:
            on_board = (call.dropped_off_at - call.picked_up_at).total_seconds()
            direct_time = direct / (ridden / driving)
            detour_time.append(on_board / direct_time - 1)
    return detour_distance, detour_time, pooled


async def _service_seconds(
    session: AsyncSession,
    region: RegionRow,
    own_vehicles: list[str] | None,
    start: datetime,
    end: datetime,
) -> float:
    """In-service vehicle-seconds in [start, end) from the current schedule (breaks excluded)."""
    if end <= start:
        return 0.0
    query = select(VehicleRow.id).where(
        VehicleRow.region_id == region.id, VehicleRow.status == "active"
    )
    if own_vehicles is not None:
        query = query.where(VehicleRow.id.in_(own_vehicles))
    vehicles = set((await session.scalars(query)).all())
    today = end.astimezone(ZoneInfo(region.timezone)).date()
    blocks = await blocks_by_vehicle(session, region.id, today)
    return sum(
        VehicleSchedule(vehicle_blocks, region.timezone).service_seconds(start, end)
        for vehicle_id, vehicle_blocks in blocks.items()
        if vehicle_id in vehicles
    )


def _mean(values: list[float]) -> float | None:
    return round(fmean(values), 1) if values else None


def _percent(ratios: list[float]) -> float | None:
    return round(fmean(ratios) * 100, 1) if ratios else None
