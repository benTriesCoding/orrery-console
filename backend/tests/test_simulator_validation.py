"""Plausible service figures for a demo week (PLAN 13.6, D-196): waits, detours, shared
rides, promised windows and outcomes stay in the ranges a working on-demand service shows.

These guard the whole simulation (roads, dispatch, booking and personas together): a change
that makes the demo implausible fails here, even when every part's own tests still pass.
"""

import statistics
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.kinds import CallStatus
from simulator.records import CallRecord, ListSink
from simulator.seed_world import load_seed_world
from tests.sim_helpers import DEMO_FOLDER

LUMEN_VALLEY = DEMO_FOLDER.parent / "lumen-valley-demo"


@cache
def week(folder: Path) -> ListSink:
    """Monday to Sunday at the region's own volume, from Monday 00:00 local time."""
    world = load_seed_world(folder)
    assert world.demand_profile is not None
    zone = ZoneInfo(world.timezone)
    start = datetime(2026, 10, 5, tzinfo=zone).astimezone(UTC)
    sink = ListSink()
    demand = DemandSettings(calls_per_day=world.demand_profile.weekday)
    Engine(world, seed=42, start=start, sink=sink, demand=demand).advance_to(
        start + timedelta(days=7)
    )
    return sink


FOLDERS = pytest.mark.parametrize("folder", [DEMO_FOLDER, LUMEN_VALLEY], ids=["DJ", "LV"])


@FOLDERS
def test_outcomes_follow_the_targets(folder: Path) -> None:
    calls = [c for c in week(folder).calls.values() if c.status not in OPEN]
    shares = Counter(c.status for c in calls)
    total = len(calls)

    assert 1500 <= total <= 2100  # 5 weekdays of ~290 and a quieter weekend
    assert 0.65 <= shares[CallStatus.COMPLETED] / total <= 0.82
    assert 0.12 <= shares[CallStatus.CANCELLED_RIDER] / total <= 0.24  # FR-SIM-06 + declines
    assert 0.03 <= shares[CallStatus.CANCELLED_SYSTEM] / total <= 0.10
    assert 0.02 <= shares[CallStatus.NO_SHOW] / total <= 0.06


@FOLDERS
def test_waits_and_promised_windows(folder: Path) -> None:
    done = _completed(folder)
    waits = sorted(_wait_min(c) for c in done)

    assert 3 <= statistics.median(waits) <= 10
    assert waits[int(0.9 * len(waits))] <= 30
    windowed = [c for c in done if c.pickup_window_until is not None]
    assert len(windowed) == len(done)  # every completed call had a window (D-194)
    on_time = [
        c for c in windowed if c.picked_up_at <= c.pickup_window_until + timedelta(seconds=1)
    ]
    assert len(on_time) / len(windowed) >= 0.95


@FOLDERS
def test_rides_shared_and_not_too_long(folder: Path) -> None:
    sink = week(folder)
    done = _completed(folder)
    shared = {
        call_id for trip in sink.trips if len(trip.call_ids) >= 2 for call_id in trip.call_ids
    }
    rides = [(c.dropped_off_at - c.picked_up_at).total_seconds() / 60 for c in done]
    km = sum(trip.distance_m for trip in sink.trips) / 1000

    assert 0.15 <= sum(c.id in shared for c in done) / len(done) <= 0.6
    assert 4 <= statistics.median(rides) <= 20
    assert max(rides) <= 75  # the detour limit keeps even the longest ride reasonable
    assert 3 <= km / len(done) <= 9  # vehicle km per rider carried


OPEN = (CallStatus.REQUESTED, CallStatus.ASSIGNED, CallStatus.WAITING_PICKUP, CallStatus.ON_BOARD)


def _completed(folder: Path) -> list[CallRecord]:
    return [c for c in week(folder).calls.values() if c.status == CallStatus.COMPLETED]


def _wait_min(call: CallRecord) -> float:
    assert call.picked_up_at is not None
    return (call.picked_up_at - (call.reserved_for or call.requested_at)).total_seconds() / 60
