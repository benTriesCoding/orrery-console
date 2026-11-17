"""Demand from personas (PLAN 13.5, D-195): the seed's demand.json, riders with homes and
habits, weekday and weekend days, ways back home, errands, and the engine dropping a way
back whose way out failed."""

import json
import statistics
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from simulator.demand import CallPlan, DemandSettings, PersonaDemand, demand_for
from simulator.engine import Engine
from simulator.kinds import BookingType, CallStatus, StopCallType
from simulator.personas import (
    ERRAND,
    FIRST_START_MIN,
    LAST_RETURN_MIN,
    PERSONAS,
    DemandDataError,
    DemandProfile,
    load_demand_profile,
)
from simulator.records import CallRecord, ListSink
from simulator.rng import RandomStreams
from tests.sim_helpers import DEMO_FOLDER, demo_world, random_world

SEOUL = ZoneInfo("Asia/Seoul")
MONDAY = date(2026, 10, 5)
FAILED = (CallStatus.CANCELLED_RIDER, CallStatus.CANCELLED_SYSTEM, CallStatus.NO_SHOW)
SEED_DIR = DEMO_FOLDER.parent


def _demand(per_day: float = 300, seed: int = 42) -> PersonaDemand:
    model = demand_for(
        demo_world(), RandomStreams(seed).stream("demand"), DemandSettings(calls_per_day=per_day)
    )
    assert isinstance(model, PersonaDemand)
    return model


def _hour_after(call: CallRecord) -> datetime:
    return (call.reserved_for or call.requested_at) + timedelta(hours=1)


def _local_minutes(at: datetime) -> int:
    local = at.astimezone(SEOUL)
    return local.hour * 60 + local.minute


# ---------------------------------------------------------------- the seed files


@pytest.mark.parametrize("folder", ["daejeon-demo", "lumen-valley-demo"])
def test_each_demo_region_has_a_valid_demand_file(folder: str) -> None:
    path = SEED_DIR / folder
    codes = [
        f["properties"]["code"]
        for f in json.loads((path / "stops.geojson").read_text("utf-8"))["features"]
    ]

    profile = load_demand_profile(path, codes)

    assert profile is not None
    assert profile.weekday == 300
    assert profile.calls_per_day["sunday"] < profile.calls_per_day["saturday"] < 300
    assert set(profile.personas) == set(PERSONAS)
    assert sum(profile.personas.values()) == pytest.approx(1)
    assert profile.places["home"]


def test_a_broken_demand_file_names_every_problem() -> None:
    data: dict[str, Any] = {
        "calls_per_day": {"weekday": 300, "saturday": -1},
        "personas": {"commuter": 1, "pilot": 0.5},
        "places": {"home": [], "work": ["XX9"], "moon": ["DJ1"]},
    }

    with pytest.raises(DemandDataError) as error:
        DemandProfile.from_data(data, ["DJ1", "DJ2"])

    message = str(error.value)
    for problem in (
        "calls_per_day needs exactly",
        "unknown persona 'pilot'",
        "no such stop XX9",
        "unknown kind of place 'moon'",
        "places.home needs at least one stop",
    ):
        assert problem in message


def test_a_region_without_a_demand_file_keeps_calls_at_random(tmp_path: Path) -> None:
    assert load_demand_profile(tmp_path, ["DJ1"]) is None
    model = demand_for(random_world(), RandomStreams(1).stream("demand"), DemandSettings())
    assert not isinstance(model, PersonaDemand)


# ---------------------------------------------------------------- riders


def test_riders_follow_the_persona_shares_and_live_at_homes() -> None:
    model = _demand()
    riders = model.planner.riders
    profile = demo_world().demand_profile
    assert profile is not None

    shares = Counter(rider.persona for rider in riders)
    for persona, share in profile.personas.items():
        assert shares[persona] / len(riders) == pytest.approx(share, abs=0.07)
    assert {rider.home for rider in riders} <= set(profile.places["home"])
    seniors = [rider for rider in riders if rider.persona == "senior"]
    assert all(set(r.usual["clinic"]) <= set(profile.places["clinic"]) for r in seniors)
    assert [r.persona for r in _demand().planner.riders] == [r.persona for r in riders]  # stable


# ---------------------------------------------------------------- days


def test_a_weekday_has_its_volume_with_a_morning_peak_and_weekends_have_less() -> None:
    planner = _demand().planner
    weekdays = [len(planner.day(MONDAY + timedelta(days=n)).calls) for n in range(5)]
    saturday = len(planner.day(MONDAY + timedelta(days=5)).calls)
    sunday = len(planner.day(MONDAY + timedelta(days=6)).calls)

    # Planned calls: a little above the volume, as some ways back will not be made.
    assert 300 <= statistics.mean(weekdays) <= 380
    assert sunday < saturday < min(weekdays)
    hours = planner.day(MONDAY + timedelta(days=1)).per_hour
    assert hours[7] + hours[8] > 2 * (hours[12] + hours[13])  # going to work and school
    assert sum(hours[h] for h in range(0, 4)) == 0 and sum(hours[h] for h in range(22, 24)) == 0


def test_a_day_is_the_same_whenever_it_is_planned() -> None:
    first = _demand().planner
    second = _demand().planner
    second.day(MONDAY + timedelta(days=3))  # another day first

    assert first.day(MONDAY).calls == second.day(MONDAY).calls
    assert _demand(seed=43).planner.day(MONDAY).calls != first.day(MONDAY).calls


def test_ways_back_follow_their_way_out_and_service_hours() -> None:
    calls = _demand().planner.day(MONDAY).calls
    out = {call.tour: call for call in calls if not call.returning}

    backs = [call for call in calls if call.returning]
    assert len(backs) > 0.6 * len(out)
    for back in backs:
        first = out[back.tour]
        assert (back.from_code, back.to_code) == (first.to_code, first.from_code)
        assert (back.reserved_for or back.requested_at) > (first.reserved_for or first.requested_at)
        assert _local_minutes(back.reserved_for or back.requested_at) <= LAST_RETURN_MIN
    for call in calls:
        when = call.reserved_for or call.requested_at
        assert _local_minutes(when) >= FIRST_START_MIN - 5  # 5-minute reservation steps


def test_bookings_ahead_follow_the_stops_call_types() -> None:
    world = demo_world()
    stops = {stop.code: stop for stop in world.stops}
    calls = [c for n in range(7) for c in _demand().planner.day(MONDAY + timedelta(days=n)).calls]

    for call in calls:
        stop = stops.get(call.from_code)
        if stop is None or not stop.active:
            continue
        if stop.call_type == StopCallType.RESERVATION:
            assert call.reserved_for is not None, call
        elif stop.call_type == StopCallType.ON_DEMAND:
            assert call.reserved_for is None, call
    booked = [c for c in calls if c.reserved_for is not None]
    assert 0.05 < len(booked) / len(calls) < 0.25
    for call in booked:
        lead = (call.reserved_for - call.requested_at).total_seconds() / 60
        assert 30 <= lead <= 120 and lead % 5 == 0


def test_errands_reach_stops_outside_the_usual_places() -> None:
    model = _demand()
    profile = demo_world().demand_profile
    assert profile is not None
    usual = {code for codes in profile.places.values() for code in codes}
    by_id = {stop.id: stop for stop in demo_world().stops}
    start = datetime(2026, 10, 5, tzinfo=SEOUL).astimezone(UTC)

    reached: set[str] = set()
    errands = 0
    moment = model.next_arrival(start)
    while moment < start + timedelta(days=7):
        planned_errand = model.planner._queue[0].to_code == ERRAND
        plan = model.plan_call(moment)
        if plan is not None and planned_errand:
            errands += 1
            reached.add(by_id[plan.dropoff_stop_id].code)
        moment = model.next_arrival(moment)

    assert errands > 50
    assert reached - usual  # e.g. the depot, a bridge, a stop added in the console


def test_pickups_are_expected_at_homes_in_the_morning() -> None:
    model = _demand()
    profile = demo_world().demand_profile
    assert profile is not None
    by_id = {stop.id: stop.code for stop in demo_world().stops}

    weights = model.pickup_weights(datetime(2026, 10, 6, 7, 0, tzinfo=SEOUL))

    assert sum(weights.values()) == pytest.approx(1)
    at_home = sum(w for stop_id, w in weights.items() if by_id[stop_id] in profile.places["home"])
    assert at_home > 0.6
    assert len(set(weights.values())) > 1  # not even, unlike calls at random


# ---------------------------------------------------------------- in the engine


def test_no_way_back_when_the_way_out_failed() -> None:
    world = demo_world()
    start = datetime(2026, 10, 5, tzinfo=SEOUL).astimezone(UTC)
    sink = ListSink()
    engine = Engine(world, seed=5, start=start, sink=sink, demand=DemandSettings(calls_per_day=300))
    planned: list[CallPlan] = []
    demand = engine._demand
    original = demand.plan_call

    def recording(at: datetime) -> CallPlan | None:
        plan = original(at)
        if plan is not None:
            planned.append(plan)
        return plan

    demand.plan_call = recording  # type: ignore[method-assign]
    engine.advance_to(start + timedelta(days=1))

    calls = {(c.passenger_id, c.requested_at): c for c in sink.calls.values()}
    out = {p.tour: calls.get((p.passenger_id, p.requested_at)) for p in planned if not p.returning}
    made = dropped = 0
    for back in (p for p in planned if p.returning):
        first = out.get(back.tour)
        created = (back.passenger_id, back.requested_at) in calls
        if first is None:
            continue
        if first.status == CallStatus.COMPLETED:
            made += created
        # A failed call ends within an hour of its time (30 minutes without a vehicle).
        elif first.status in FAILED and _hour_after(first) < back.requested_at:
            assert not created, (first, back)
            dropped += 1
    assert made > 50 and dropped > 5


def test_a_week_of_persona_demand_in_the_engine() -> None:
    world = demo_world()
    start = datetime(2026, 10, 5, tzinfo=SEOUL).astimezone(UTC)
    sink = ListSink()
    Engine(
        world, seed=42, start=start, sink=sink, demand=DemandSettings(calls_per_day=300)
    ).advance_to(start + timedelta(days=7))

    calls = list(sink.calls.values())
    per_day = Counter(c.requested_at.astimezone(SEOUL).weekday() for c in calls)
    assert 240 <= statistics.mean(per_day[d] for d in range(5)) <= 340
    assert per_day[6] < per_day[5] < min(per_day[d] for d in range(5))
    riders = Counter(c.passenger_id for c in calls)
    assert len(riders) > 0.7 * len(world.passengers)
    assert riders.most_common(1)[0][1] > 3 * statistics.median(riders.values())  # regulars
    done = [c for c in calls if c.status == CallStatus.COMPLETED]
    assert 0.65 < len(done) / len(calls) < 0.85
    assert any(c.booking_type == BookingType.RESERVATION for c in done)


def test_all_day_mode_keeps_calls_at_random() -> None:
    world = replace(demo_world(), hourly_profile=(2.0,) * 24)

    model = demand_for(world, RandomStreams(1).stream("demand"), DemandSettings())

    assert not isinstance(model, PersonaDemand)
