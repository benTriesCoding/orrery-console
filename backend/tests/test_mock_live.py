"""MockProvider with the simulator (Phase 4.7, FR-SIM-08): saved changes, snapshot, lists.

The runtime is driven by hand here: a fake wall clock and explicit tick() calls, so a
test simulates hours in a moment and never waits for the background loop.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.providers.errors import NotFoundError
from app.providers.mock.models import (
    CallRow,
    EventRow,
    OperatorRow,
    RegionRow,
    TripCallRow,
    TripRow,
    VehicleLiveStateRow,
    VehicleRow,
)
from app.providers.mock.provider import MockProvider
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.providers.mock.runtime import RegionUpdate, SimulationRuntime
from app.providers.mock.world_loader import load_world
from app.schemas.enums import CallStatus, EventType
from app.schemas.query import Query, RegionScope

MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
OPEN = {"requested", "assigned", "waiting_pickup", "on_board"}


class FakeWall:
    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds


@dataclass
class Sim:
    runtime: SimulationRuntime
    wall: FakeWall
    dj: str
    own_operator: str

    async def run(self, minutes: int, step: int = 10) -> None:
        """Simulate `minutes` (at 60x, one tick per `step` simulated minutes)."""
        for _ in range(minutes // step):
            self.wall.seconds += step  # step wall seconds x 60 = step simulated minutes
            await self.runtime.tick()


@pytest.fixture
async def sim(seeded_database: str) -> AsyncIterator[Sim]:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        own = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert own is not None
    wall = FakeWall()
    runtime = SimulationRuntime(sessionmaker, seed=42, speed=60, start=MONDAY_9AM, wall=wall)
    await runtime.load()
    yield Sim(runtime, wall, dj, own)


def provider() -> MockProvider:
    return MockProvider(settings=get_settings())  # SIM_ENABLED=false in tests: no own runtime


def scope_of(region_id: str, operator_id: str | None = None) -> RegionScope:
    return RegionScope(region_ids=frozenset({region_id}), operator_id=operator_id)


async def count(session: AsyncSession, model: type, *conditions: object) -> int:
    statement = select(func.count()).select_from(model)
    for condition in conditions:
        statement = statement.where(condition)  # type: ignore[arg-type]
    return int(await session.scalar(statement) or 0)


# ---------------------------------------------------------------- world from the database


async def test_the_world_is_built_from_the_database(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        region = await session.scalar(select(RegionRow).where(RegionRow.code == "DJ"))
        assert region is not None
        world = await load_world(session, region, MONDAY_9AM.date())

    assert world is not None
    assert world.timezone == "Asia/Seoul"
    assert len(world.stops) == 40 and len(world.active_stops) == 39
    assert [stop.code for stop in world.stops[:3]] == ["DJ1", "DJ2", "DJ3"]
    assert sorted(v.name for v in world.vehicles) == ["DJ-T", *[f"DJ0{i}" for i in range(1, 7)]]
    by_name = {v.name: v for v in world.vehicles}
    assert by_name["DJ-T"].blocks == ()
    assert len(by_name["DJ01"].blocks) == 7 * 7  # seven blocks a day, every day
    assert all(v.driver_id for v in world.vehicles if v.name != "DJ-T")
    assert len(world.passengers) > 250  # the active riders among the 300
    (rules,) = world.rules.values()
    assert (rules.max_wait_s, rules.max_detour_pct) == (3600, 50)


async def test_vehicles_that_are_not_active_are_left_out(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(VehicleRow).where(VehicleRow.display_name == "DJ06").values(status="maintenance")
        )
        await session.commit()
        region = await session.scalar(select(RegionRow).where(RegionRow.code == "DJ"))
        assert region is not None
        world = await load_world(session, region, MONDAY_9AM.date())

    assert world is not None
    assert "DJ06" not in {v.name for v in world.vehicles}


# ---------------------------------------------------------------- saving (FR-SIM-08)


async def test_every_change_is_saved(sim: Sim) -> None:
    await sim.run(minutes=120)

    async with get_sessionmaker()() as session:
        calls = (await session.scalars(select(CallRow).where(CallRow.region_id == sim.dj))).all()
        events = (await session.scalars(select(EventRow).where(EventRow.region_id == sim.dj))).all()
        assert len(calls) >= 5
        assert {call.status for call in calls} <= {status.value for status in CallStatus}
        assert any(call.status == "completed" for call in calls)
        assert {event.type for event in events} <= {kind.value for kind in EventType}
        created = (EventRow.type == "call_created", EventRow.region_id == sim.dj)
        assert await count(session, EventRow, *created) == len(calls)
        assert await count(session, TripRow, TripRow.region_id == sim.dj) > 0
        assert await count(session, TripCallRow) > 0
        # Seven vehicles in each region (DJ and LV); both regions' changes are saved.
        assert await count(session, VehicleLiveStateRow) == 14
        in_dj = VehicleLiveStateRow.region_id == sim.dj
        assert await count(session, VehicleLiveStateRow, in_dj) == 7
        latest = await session.scalar(select(func.max(VehicleLiveStateRow.updated_at)))
        assert latest == MONDAY_9AM + timedelta(minutes=120)


async def test_listeners_get_each_ticks_changes(sim: Sim) -> None:
    updates: list[RegionUpdate] = []
    sim.runtime.add_listener(updates.append)

    await sim.run(minutes=60)

    assert len(updates) == 12  # one per tick and region (DJ and LV)
    dj = [update for update in updates if update.region_id == sim.dj]
    assert len(dj) == 6 and all(len(update.states) == 7 for update in dj)
    assert any(update.events for update in dj)
    assert any(update.calls for update in dj)
    assert dj[-1].ts == MONDAY_9AM + timedelta(minutes=60)
    sim.runtime.remove_listener(updates.append)
    await sim.run(minutes=10)
    assert len(updates) == 12


async def test_a_restart_closes_calls_left_open(sim: Sim) -> None:
    await sim.run(minutes=60)
    async with get_sessionmaker()() as session:
        before = await count(session, CallRow, CallRow.status.in_(OPEN))

    restarted = SimulationRuntime(
        get_sessionmaker(), seed=42, speed=1, start=MONDAY_9AM + timedelta(hours=2)
    )
    await restarted.load()

    async with get_sessionmaker()() as session:
        assert await count(session, CallRow, CallRow.status.in_(OPEN)) == 0
        closed = await count(session, CallRow, CallRow.cancel_reason == "simulator_restart")
    assert closed == before


# ---------------------------------------------------------------- live snapshot


async def test_snapshot_shows_vehicles_states_drivers_calls_and_events(sim: Sim) -> None:
    await sim.run(minutes=90)

    snapshot = await provider().get_live_snapshot(scope_of(sim.dj))

    assert snapshot.region_id == sim.dj
    assert len(snapshot.vehicles) == 7
    assert [s.vehicle_id for s in snapshot.live_states] == [v.id for v in snapshot.vehicles]
    driver_ids = {d.id for d in snapshot.drivers}
    assert {s.driver_id for s in snapshot.live_states if s.driver_id} == driver_ids
    assert all(call.status in OPEN for call in snapshot.active_calls)
    assert 0 < len(snapshot.recent_events) <= 50
    times = [event.ts for event in snapshot.recent_events]
    assert times == sorted(times, reverse=True)


async def test_operators_see_only_their_own_fleet(sim: Sim) -> None:
    await sim.run(minutes=60)
    async with get_sessionmaker()() as session:
        other = OperatorRow(
            region_id=sim.dj,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.commit()

    own = await provider().get_live_snapshot(scope_of(sim.dj, sim.own_operator))
    foreign = await provider().get_live_snapshot(scope_of(sim.dj, other.id))

    assert len(own.vehicles) == 7 and own.recent_events
    assert foreign.vehicles == [] and foreign.live_states == []
    assert foreign.active_calls == [] and foreign.recent_events == []
    trips = await provider().list_trips(scope_of(sim.dj, other.id), Query())
    assert trips.total == 0


async def test_a_missing_region_is_not_found(seeded_database: str) -> None:
    with pytest.raises(NotFoundError):
        await provider().get_live_snapshot(scope_of("no-such-region"))
    with pytest.raises(NotFoundError):
        await provider().list_stops(scope_of("no-such-region"), Query())


async def test_snapshot_without_a_running_simulator_is_empty_but_valid(
    seeded_database: str,
) -> None:
    async with get_sessionmaker()() as session:
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None

    snapshot = await provider().get_live_snapshot(scope_of(dj))

    assert len(snapshot.vehicles) == 7
    assert snapshot.live_states == [] and snapshot.active_calls == []


# ---------------------------------------------------------------- lists


async def test_list_stops_pages_filters_and_searches(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None
    stops = provider()

    everything = await stops.list_stops(scope_of(dj), Query(page_size=100))
    first_page = await stops.list_stops(scope_of(dj), Query(page_size=10))
    reservation = await stops.list_stops(
        scope_of(dj), Query(page_size=100, filters={"call_type": "reservation"})
    )
    found = await stops.list_stops(scope_of(dj), Query(q="SCIENCE PARK NORTH"))

    assert everything.total == 40
    assert [stop.code for stop in everything.items[:11]] == [f"DJ{i}" for i in range(1, 12)]
    assert (first_page.total, len(first_page.items), first_page.page_size) == (40, 10, 10)
    assert reservation.total == 6
    assert [stop.code for stop in found.items] == ["DJ1"]
    areas = await stops.list_service_areas(scope_of(dj), Query())
    assert [area.kind for area in areas.items] == ["boundary", "green_zone"]


async def test_list_calls_and_trips_by_period_and_vehicle(sim: Sim) -> None:
    await sim.run(minutes=120)
    mock = provider()
    first_hour = Query(
        page_size=100, period_start=MONDAY_9AM, period_end=MONDAY_9AM + timedelta(hours=1)
    )

    calls = await mock.list_calls(scope_of(sim.dj), Query(page_size=100))
    early = await mock.list_calls(scope_of(sim.dj), first_hour)
    trips = await mock.list_trips(scope_of(sim.dj), Query(page_size=100))

    assert calls.total > early.total > 0
    assert all(
        MONDAY_9AM <= call.requested_at < MONDAY_9AM + timedelta(hours=1) for call in early.items
    )
    requested = [call.requested_at for call in calls.items]
    assert requested == sorted(requested, reverse=True)
    assert trips.total > 0 and any(trip.call_ids for trip in trips.items)
    vehicle = trips.items[0].vehicle_id
    one_vehicle = await mock.list_trips(
        scope_of(sim.dj), Query(page_size=100, filters={"vehicle_id": vehicle})
    )
    assert one_vehicle.total > 0 and {t.vehicle_id for t in one_vehicle.items} == {vehicle}


# ---------------------------------------------------------------- provider lifecycle


async def test_start_runs_the_simulator_only_when_enabled(seeded_database: str) -> None:
    settings = get_settings().model_copy(update={"sim_enabled": True, "sim_backfill_days": 0})
    enabled = MockProvider(settings=settings)
    disabled = provider()

    await enabled.start()
    await disabled.start()
    try:
        assert enabled.runtime is not None and enabled.runtime.region_ids
        assert disabled.runtime is None
        async with get_sessionmaker()() as session:
            # First positions saved at once: seven vehicles in each region (DJ and LV).
            assert await count(session, VehicleLiveStateRow) == 14
    finally:
        await enabled.close()
        await disabled.close()
    assert enabled.runtime is None


async def test_every_region_gets_the_configured_call_volume(seeded_database: str) -> None:
    settings = get_settings().model_copy(
        update={"sim_enabled": True, "sim_backfill_days": 0, "sim_calls_per_day": 480.0}
    )
    enabled = MockProvider(settings=settings)
    await enabled.start()
    try:
        assert enabled.runtime is not None
        for region_id in enabled.runtime.region_ids:
            async with enabled.runtime.engine_for(region_id) as engine:
                assert engine is not None and engine.demand.calls_per_day == 480.0
    finally:
        await enabled.close()
    assert get_settings().sim_calls_per_day == 150.0  # the tests' own volume (conftest)


def test_one_weekday_volume_applies_to_every_region_by_default() -> None:
    # The owner's choice (D-197): 300 calls a weekday in every region, unless set otherwise.
    assert Settings.model_fields["sim_calls_per_day"].default == 300.0


async def test_route_paths_need_a_running_simulation(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        vehicle = await session.scalar(select(VehicleRow.id).where(VehicleRow.region_id == dj))
    assert vehicle is not None
    assert await provider().get_route_paths(scope_of(dj), [vehicle]) == []
    assert (await provider().capabilities()).route_paths is True
