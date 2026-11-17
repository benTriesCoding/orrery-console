"""SIM_ALL_DAY: vehicles in service around the clock, for demos at any hour (D-115).

The seeded service runs 06:00-22:00 Asia/Seoul with two vehicles resting at weekends
(D-062, D-025). With SIM_ALL_DAY=true every vehicle that has a schedule serves all day,
every day, and calls also come at night; the stored schedule is unchanged.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.providers.mock.provider import MockProvider
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.schemas.enums import LiveStatus as ApiLiveStatus
from app.schemas.query import RegionScope
from simulator.demand import ALL_DAY_PROFILE, HOURLY_PROFILE
from simulator.engine import Engine
from simulator.kinds import LiveStatus
from simulator.records import ListSink
from simulator.schedule import VehicleSchedule, around_the_clock
from simulator.world import World
from tests.sim_helpers import demo_world

SEOUL = ZoneInfo("Asia/Seoul")
SATURDAY_3AM = datetime(2026, 10, 3, 3, 0, tzinfo=SEOUL).astimezone(UTC)


def all_day_world() -> World:
    """The demo world as world_loader builds it with SIM_ALL_DAY=true."""
    world = demo_world()
    vehicles = tuple(replace(v, blocks=around_the_clock(v.blocks)) for v in world.vehicles)
    return replace(world, vehicles=vehicles, hourly_profile=ALL_DAY_PROFILE)


def test_around_the_clock_serves_every_hour_of_every_day() -> None:
    dj01 = next(v for v in demo_world().vehicles if v.name == "DJ01")
    schedule = VehicleSchedule(around_the_clock(dj01.blocks), "Asia/Seoul")

    for hours in range(0, 7 * 24, 5):
        assert schedule.status_at(SATURDAY_3AM + timedelta(hours=hours)) == LiveStatus.IN_SERVICE
    assert schedule.next_change(SATURDAY_3AM) is None


def test_a_vehicle_without_a_schedule_stays_offline() -> None:
    assert around_the_clock(()) == ()


def test_the_all_day_profile_keeps_the_peaks_and_fills_the_night() -> None:
    assert len(ALL_DAY_PROFILE) == 24
    assert all(weight > 0 for weight in ALL_DAY_PROFILE)
    assert [w for w in ALL_DAY_PROFILE if w > 2] == [w for w in HOURLY_PROFILE if w > 2]


@pytest.mark.parametrize("all_day", [False, True], ids=["seeded", "allday"])
def test_engine_at_night(all_day: bool) -> None:
    world = all_day_world() if all_day else demo_world()
    sink = ListSink()
    engine = Engine(world, seed=42, start=SATURDAY_3AM, sink=sink)
    engine.advance_to(SATURDAY_3AM + timedelta(hours=2))

    names = {vehicle.id: vehicle.name for vehicle in world.vehicles}
    statuses = {names[state.vehicle_id]: state.status for state in engine.vehicle_states()}
    serving = [name for name, status in statuses.items() if status == LiveStatus.IN_SERVICE]
    if all_day:
        assert sorted(serving) == ["DJ01", "DJ02", "DJ03", "DJ04", "DJ05", "DJ06"]
        assert statuses["DJ-T"] == LiveStatus.OFFLINE  # no schedule at all
        assert sink.calls  # riders call at night too
    else:
        assert serving == []
        assert not sink.calls


async def test_the_mock_provider_follows_the_setting(
    seeded_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        own = await operator_id_by_seed_key(session, dj, "hanbit-transit")
    scope = RegionScope(region_ids=frozenset({dj}))
    night = (SATURDAY_3AM - timedelta(hours=3), SATURDAY_3AM + timedelta(hours=2))

    # Occupancy divides by scheduled service hours: none at night with the seeded week.
    seeded = await MockProvider(settings=get_settings()).get_kpis(scope, *night)
    assert seeded.occupancy is None

    monkeypatch.setenv("SIM_ALL_DAY", "true")
    get_settings.cache_clear()
    runtime = SimulationRuntime(sessionmaker, seed=42, speed=1, start=SATURDAY_3AM)
    await runtime.load()
    await runtime.tick()
    provider = MockProvider(settings=get_settings())

    snapshot = await provider.get_live_snapshot(scope)
    in_service = [s for s in snapshot.live_states if s.status == ApiLiveStatus.IN_SERVICE]
    assert len(in_service) == 6
    assert (await provider.get_kpis(scope, *night)).occupancy == 0.0
    # The stored schedule is unchanged (the Schedule page shows the seeded week).
    assert own is not None
    current = await provider.get_schedule(scope, own, SATURDAY_3AM.date())
    assert min(block.start_time for block in current.blocks) == "06:00"
