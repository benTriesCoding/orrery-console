"""30-day history on first start (Phase 4.8, FR-SIM-02).

Tests backfill one or two days (the code path is the same as for 30) so they stay fast.
Counts are for the Daejeon region unless a test says otherwise; every seeded region gets
its own history, from midnight in its own time (D-178).
"""

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.providers.mock.models import (
    CallRow,
    EventRow,
    StopRow,
    TripCallRow,
    TripRow,
    VehicleLiveStateRow,
)
from app.providers.mock.provider import MockProvider
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime, history_start

SEOUL = ZoneInfo("Asia/Seoul")
PACIFIC = ZoneInfo("America/Los_Angeles")
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=SEOUL).astimezone(UTC)
SATURDAY_MIDNIGHT = datetime(2026, 10, 3, 0, 0, tzinfo=SEOUL).astimezone(UTC)
OPEN = ("requested", "assigned", "waiting_pickup", "on_board")


def runtime(days: int, start: datetime = MONDAY_9AM) -> SimulationRuntime:
    return SimulationRuntime(get_sessionmaker(), seed=42, speed=60, start=start, backfill_days=days)


async def region_id(code: str = "DJ") -> str:
    async with get_sessionmaker()() as session:
        found = await region_id_by_code(session, code)
    assert found is not None
    return found


async def table_counts(code: str = "DJ") -> dict[str, int]:
    """Rows of the region's simulation data (trip_calls through their trips)."""
    region = await region_id(code)
    async with get_sessionmaker()() as session:
        counts = {
            model.__tablename__: int(
                await session.scalar(
                    select(func.count()).select_from(model).where(model.region_id == region)
                )
                or 0
            )
            for model in (CallRow, TripRow, EventRow, VehicleLiveStateRow)
        }
        counts["trip_calls"] = int(
            await session.scalar(
                select(func.count())
                .select_from(TripCallRow)
                .join(TripRow, TripRow.id == TripCallRow.trip_id)
                .where(TripRow.region_id == region)
            )
            or 0
        )
    return counts


async def test_first_start_saves_the_history(seeded_database: str) -> None:
    sim = runtime(days=2)
    await sim.load()

    await sim.backfill()

    counts = await table_counts()
    # Saturday, Sunday and Monday to 09:00 at the region's own volume (demand.json, D-195):
    # about 220 + 170 + the morning peak of 300.
    assert 400 <= counts["calls"] <= 600
    assert counts["trips"] > 0 and counts["trip_calls"] > 0 and counts["events"] > 0
    dj = CallRow.region_id == await region_id()
    async with get_sessionmaker()() as session:
        first = await session.scalar(select(func.min(CallRow.requested_at)).where(dj))
        last = await session.scalar(select(func.max(CallRow.requested_at)).where(dj))
        finished = await session.scalar(
            select(func.count()).select_from(CallRow).where(dj, CallRow.status.not_in(OPEN))
        )
    assert first is not None and last is not None
    assert SATURDAY_MIDNIGHT <= first < SATURDAY_MIDNIGHT + timedelta(hours=8)
    assert last <= MONDAY_9AM
    assert (finished or 0) >= counts["calls"] - 20  # only calls still running at 09:00 are open


async def test_every_region_gets_its_own_history_in_its_own_time(
    seeded_database: str,
) -> None:
    sim = runtime(days=2)
    await sim.load()

    await sim.backfill()

    # Monday 09:00 in Seoul is Sunday 17:00 in Lumen Valley: two days and seventeen hours.
    counts = await table_counts("LV")
    assert 500 <= counts["calls"] <= 760  # a weekday, Saturday and most of Sunday (D-195)
    assert counts["trips"] > 0 and counts["events"] > 0
    lv = CallRow.region_id == await region_id("LV")
    async with get_sessionmaker()() as session:
        first = await session.scalar(select(func.min(CallRow.requested_at)).where(lv))
        other_stops = await session.scalar(  # calls of LV that start at another region's stop
            select(func.count())
            .select_from(CallRow)
            .join(StopRow, StopRow.id == CallRow.pickup_stop_id)
            .where(lv, StopRow.region_id != CallRow.region_id)
        )
    assert first is not None
    friday_midnight = datetime(2026, 10, 2, 0, 0, tzinfo=PACIFIC).astimezone(UTC)
    assert friday_midnight <= first < friday_midnight + timedelta(hours=8)
    assert other_stops == 0


async def test_the_history_continues_live_without_a_gap(seeded_database: str) -> None:
    sim = runtime(days=1)
    await sim.load()
    await sim.backfill()
    open_calls = CallRow.status.in_(OPEN), CallRow.region_id == await region_id()
    async with get_sessionmaker()() as session:
        open_before = set((await session.scalars(select(CallRow.id).where(*open_calls))).all())

    await sim.tick()  # the same simulation carries on: open calls are not closed
    async with get_sessionmaker()() as session:
        restarted = await session.scalar(
            select(func.count())
            .select_from(CallRow)
            .where(CallRow.cancel_reason == "simulator_restart")
        )
    assert restarted == 0
    assert open_before  # at 09:00 on a Monday some calls are in progress
    assert (await table_counts())["vehicle_live_states"] == 7


async def test_backfill_runs_only_once(seeded_database: str) -> None:
    first = runtime(days=1)
    await first.load()
    await first.backfill()
    before = await table_counts()

    later = runtime(days=1, start=MONDAY_9AM + timedelta(hours=1))
    await later.load()
    await later.backfill()  # the region already has calls: nothing to do

    assert (await table_counts())["calls"] == before["calls"]


async def test_no_backfill_when_switched_off(seeded_database: str) -> None:
    sim = runtime(days=0)
    await sim.load()
    await sim.backfill()

    assert (await table_counts())["calls"] == 0


async def test_start_returns_at_once_and_backfills_in_the_background(
    seeded_database: str,
) -> None:
    settings = get_settings().model_copy(update={"sim_enabled": True, "sim_backfill_days": 1})
    provider = MockProvider(settings=settings)

    await provider.start()
    try:
        assert provider.runtime is not None
        assert not provider.runtime.ready.is_set()  # start-up did not wait for the history
        await asyncio.wait_for(provider.runtime.ready.wait(), timeout=60)
        counts = await table_counts()
        assert counts["calls"] > 100 and counts["vehicle_live_states"] == 7
    finally:
        await provider.close()


@pytest.mark.parametrize("days", [1, 30])
def test_history_starts_at_local_midnight(days: int) -> None:
    start = history_start(MONDAY_9AM, days, "Asia/Seoul")

    local = start.astimezone(SEOUL)
    assert (local.hour, local.minute) == (0, 0)
    assert local.date() == MONDAY_9AM.astimezone(SEOUL).date() - timedelta(days=days)
