"""Build the simulator's World for one region from the MockProvider tables.

The simulator never sees the database (D-005); this module translates rows into its
read-only World: active stops, active vehicles with their weekly schedule and driver,
active riders and the operating rules. IDs are the database IDs, so everything the
simulator reports can be stored as-is.

Where a vehicle starts: at the stop nearest to its last stored position (so a
restarted simulation continues where it left off), else at a stop chosen by its
place in the fleet, spread over the area.

load_vehicle() builds one vehicle the same way, for a vehicle that joins a running
simulation (created or re-activated, FR-FLEET-04); load_stops() reads the stops again after
the console changed them (FR-MAP-07); load_suspensions() reads the region's service
suspensions (FR-ADM-02), at the start and after the console changed them.

SIM_ALL_DAY=true (D-115): every vehicle that has a schedule is given service around the
clock (blocks_by_vehicle(), which the KPIs' service hours also use) and the World gets
a demand profile with calls at night. The stored schedule itself is not changed.

Roads (D-190): the World gets the roads of the region's seed folder (the one whose
region.json has the region's code), unless SIM_ROADS=false. A roads.json that cannot be
used stops the start (SeedError), so a demo never runs on half-loaded roads.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.providers.mock.models import (
    DriverRow,
    OperatingRulesRow,
    PassengerRow,
    RegionRow,
    ScheduleBlockRow,
    ScheduleRow,
    StopRow,
    SuspensionRow,
    VehicleLiveStateRow,
    VehicleRow,
)
from app.providers.mock.seed import demand_for_region, roads_for_region
from simulator.demand import ALL_DAY_PROFILE
from simulator.geo import LatLng, distance_m
from simulator.kinds import BlockKind, StopCallType
from simulator.schedule import around_the_clock
from simulator.suspensions import SimSuspension, booking_types_for
from simulator.world import (
    SimBlock,
    SimPassenger,
    SimRules,
    SimStop,
    SimVehicle,
    World,
    hhmm_to_minutes,
)


async def load_stops(session: AsyncSession, region_id: str) -> tuple[SimStop, ...]:
    """The region's stops in code order (DJ1, DJ2, ... DJ10); inactive ones get no calls."""
    stop_rows = (await session.scalars(select(StopRow).where(StopRow.region_id == region_id))).all()
    return tuple(
        SimStop(
            id=row.id,
            code=row.code,
            position=LatLng(row.lat, row.lng),
            call_type=StopCallType(row.call_type),
            active=row.status != "inactive",
            area_id=row.service_area_id,
        )
        for row in sorted(stop_rows, key=lambda row: (len(row.code), row.code))
    )


async def load_suspensions(session: AsyncSession, region_id: str) -> tuple[SimSuspension, ...]:
    """The region's suspensions, oldest registration first (ended ones never apply again,
    but stay harmless: their dates are past)."""
    rows = (
        await session.scalars(
            select(SuspensionRow)
            .where(SuspensionRow.region_id == region_id)
            .order_by(SuspensionRow.created_at, SuspensionRow.id)
        )
    ).all()
    return tuple(sim_suspension(row) for row in rows)


def sim_suspension(row: SuspensionRow) -> SimSuspension:
    """The simulator's view of a stored suspension."""
    targets = frozenset(row.target_ids)
    return SimSuspension(
        id=row.id,
        title=row.title,
        booking_types=booking_types_for(row.inactive_type),
        date_from=row.date_from,
        date_to=row.date_to,
        whole_region=row.scope_type == "region",
        area_ids=targets if row.scope_type == "service_area" else frozenset(),
        stop_ids=targets if row.scope_type == "stop" else frozenset(),
        vehicle_ids=targets if row.scope_type == "vehicle" else frozenset(),
        weekdays=frozenset(row.weekdays),
        start_min=hhmm_to_minutes(row.time_from) if row.time_from else None,
        end_min=hhmm_to_minutes(row.time_to) if row.time_to else None,
    )


async def load_world(session: AsyncSession, region: RegionRow, today: date) -> World | None:
    """The region's World, or None if it has too little data to simulate."""
    stops = await load_stops(session, region.id)
    active = [stop for stop in stops if stop.active]
    passengers = tuple(
        SimPassenger(id=row.id, public_id=row.public_id)
        for row in (
            await session.scalars(
                select(PassengerRow)
                .where(PassengerRow.region_id == region.id, PassengerRow.status == "active")
                .order_by(PassengerRow.public_id)
            )
        ).all()
    )
    if len(active) < 2 or not passengers:
        return None
    settings = get_settings()

    vehicle_rows = (
        await session.scalars(
            select(VehicleRow)
            .where(VehicleRow.region_id == region.id, VehicleRow.status == "active")
            .order_by(VehicleRow.display_name)
        )
    ).all()
    drivers = await _drivers_by_vehicle(session, region.id)
    blocks = await blocks_by_vehicle(session, region.id, today)
    last_seen = {
        row.vehicle_id: LatLng(row.lat, row.lng)
        for row in (
            await session.scalars(
                select(VehicleLiveStateRow).where(VehicleLiveStateRow.region_id == region.id)
            )
        ).all()
    }
    vehicles = tuple(
        _sim_vehicle(row, _start_stop(active, index, last_seen.get(row.id)), drivers, blocks)
        for index, row in enumerate(vehicle_rows)
    )
    rules = {
        row.operator_id: SimRules(max_wait_s=row.max_wait_s, max_detour_pct=row.max_detour_pct)
        for row in (
            await session.scalars(
                select(OperatingRulesRow).where(OperatingRulesRow.region_id == region.id)
            )
        ).all()
    }
    return World(
        region_id=region.id,
        timezone=region.timezone,
        stops=stops,
        vehicles=vehicles,
        passengers=passengers,
        rules=rules,
        suspensions=await load_suspensions(session, region.id),
        inquiry_locale=region.default_locale,
        hourly_profile=ALL_DAY_PROFILE if get_settings().sim_all_day else None,
        roads=roads_for_region(settings.seed_dir, region.code) if settings.sim_roads else None,
        # Personas (D-195), except all day, which keeps calls at random at every hour.
        demand_profile=(
            None if settings.sim_all_day else demand_for_region(settings.seed_dir, region.code)
        ),
    )


async def load_vehicle(
    session: AsyncSession, row: VehicleRow, world: World, today: date
) -> SimVehicle:
    """One vehicle of a running World, built like load_world() builds them."""
    drivers = await _drivers_by_vehicle(session, row.region_id)
    blocks = await blocks_by_vehicle(session, row.region_id, today)
    state = await session.get(VehicleLiveStateRow, row.id)
    last_seen = LatLng(state.lat, state.lng) if state is not None else None
    home = _start_stop(list(world.active_stops), len(world.vehicles), last_seen)
    return _sim_vehicle(row, home, drivers, blocks)


def _sim_vehicle(
    row: VehicleRow,
    home_stop_id: str,
    drivers: dict[str, str],
    blocks: dict[str, list[SimBlock]],
) -> SimVehicle:
    return SimVehicle(
        id=row.id,
        name=row.display_name,
        operator_id=row.operator_id,
        capacity=row.capacity,
        home_stop_id=home_stop_id,
        driver_id=drivers.get(row.id),
        blocks=tuple(blocks.get(row.id, ())),
    )


async def _drivers_by_vehicle(session: AsyncSession, region_id: str) -> dict[str, str]:
    """Each vehicle's driver: the active driver whose default vehicle it is."""
    rows = (
        await session.scalars(
            select(DriverRow)
            .where(DriverRow.region_id == region_id, DriverRow.is_active.is_(True))
            .order_by(DriverRow.registered_at, DriverRow.id)
        )
    ).all()
    drivers: dict[str, str] = {}
    for row in rows:
        if row.default_vehicle_id and row.default_vehicle_id not in drivers:
            drivers[row.default_vehicle_id] = row.id
    return drivers


async def blocks_by_vehicle(
    session: AsyncSession, region_id: str, today: date
) -> dict[str, list[SimBlock]]:
    """Weekly blocks the simulation follows, from each operator's current schedule.

    The current schedule is the latest active one in effect. With SIM_ALL_DAY every
    vehicle that has blocks is in service all day, every day instead.
    """
    schedules = (
        await session.scalars(
            select(ScheduleRow)
            .where(
                ScheduleRow.region_id == region_id,
                ScheduleRow.status == "active",
                ScheduleRow.effective_from <= today,
            )
            .order_by(ScheduleRow.effective_from.desc(), ScheduleRow.registered_at.desc())
        )
    ).all()
    current: dict[str, str] = {}  # operator ID -> schedule ID
    for schedule in schedules:
        current.setdefault(schedule.operator_id, schedule.id)
    if not current:
        return {}
    rows = (
        await session.scalars(
            select(ScheduleBlockRow)
            .where(ScheduleBlockRow.schedule_id.in_(current.values()))
            .order_by(ScheduleBlockRow.weekday, ScheduleBlockRow.start_time)
        )
    ).all()
    blocks: dict[str, list[SimBlock]] = {}
    for row in rows:
        blocks.setdefault(row.vehicle_id, []).append(
            SimBlock(
                weekday=row.weekday,
                start_min=hhmm_to_minutes(row.start_time),
                end_min=hhmm_to_minutes(row.end_time),
                kind=BlockKind(row.kind),
            )
        )
    if get_settings().sim_all_day:
        return {vehicle_id: list(around_the_clock(week)) for vehicle_id, week in blocks.items()}
    return blocks


def _start_stop(active: list[SimStop], index: int, last_seen: LatLng | None) -> str:
    if last_seen is not None:
        return min(active, key=lambda stop: distance_m(stop.position, last_seen)).id
    return active[(index * 7) % len(active)].id
