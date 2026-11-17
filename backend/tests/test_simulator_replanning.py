"""Cheapest insertion, re-planning and rebalancing (PLAN 13.3, D-193).

The planner tests use the line of stops S0..S9 (about 1 km apart) from
test_simulator_dispatch.py; the engine tests the same line in test_simulator_engine.py.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from simulator.demand import ALL_DAY_PROFILE, DemandSettings
from simulator.dispatch import CallLimits, Planner, RouteStop, StopAction
from simulator.engine import REBALANCE_IDLE_S, REBALANCE_S, Engine
from simulator.kinds import BlockKind, CallStatus, EventType
from simulator.records import ListSink
from simulator.world import SimBlock, SimVehicle
from tests.test_simulator_dispatch import KM_S, PLANNER, T0, WORLD, at_stop, call, visits
from tests.test_simulator_engine import NO_DEMAND, line_world, plan
from tests.test_simulator_engine import T0 as START

# A vehicle already on its way from S1 to S6 with a rider ("old"), and another call to
# go from S2 to S5: the same way, so fitting it in adds little driving.
OLD_LIMITS = {"old": CallLimits(T0, T0 + timedelta(hours=1), 5 * KM_S * 1.5 + 45)}
PASSING = at_stop(
    "passing",
    "S0",
    route=(
        RouteStop("S1", "old", StopAction.PICKUP, 1),
        RouteStop("S6", "old", StopAction.DROPOFF, 1),
    ),
)


# ---------------------------------------------------------------- the planner


def test_a_call_goes_to_the_vehicle_passing_by_rather_than_an_idle_one() -> None:
    idle = at_stop("idle", "S2")  # right at the pickup: it would be there first

    assignment = PLANNER.assign([idle, PASSING], call("new", "S2", "S5"), OLD_LIMITS)

    assert assignment is not None and assignment.vehicle_id == "passing"
    assert visits(assignment.route) == ["p:old@S1", "p:new@S2", "d:new@S5", "d:old@S6"]


def test_a_heavier_wait_weight_sends_the_idle_vehicle_instead() -> None:
    impatient = Planner(WORLD, wait_weight=2.0)
    idle = at_stop("idle", "S2")

    assignment = impatient.assign([idle, PASSING], call("new", "S2", "S5"), OLD_LIMITS)

    assert assignment is not None and assignment.vehicle_id == "idle"


def test_a_calls_place_scores_what_its_insertion_scored() -> None:
    found = PLANNER.best_insertion(PASSING, call("new", "S2", "S5"), OLD_LIMITS)
    assert found is not None
    assignment, score = found
    placed = replace(PASSING, route=assignment.route)
    limits = {**OLD_LIMITS, "new": assignment.limits}

    assert PLANNER.placement_score(placed, "new", limits) == pytest.approx(score)
    assert PLANNER.placement_score(placed, "nobody", limits) is None


def test_a_bound_skips_what_cannot_beat_it() -> None:
    found = PLANNER.best_insertion(PASSING, call("new", "S2", "S5"), OLD_LIMITS)
    assert found is not None
    _, score = found

    assert PLANNER.best_insertion(PASSING, call("new", "S2", "S5"), OLD_LIMITS, score - 1) is None
    again = PLANNER.best_insertion(PASSING, call("new", "S2", "S5"), OLD_LIMITS, score)
    assert again is not None and again[1] == pytest.approx(score)


# ---------------------------------------------------------------- re-planning


def _all_day(vehicle_id: str, name: str, home: str) -> SimVehicle:
    week = tuple(SimBlock(day, 0, 24 * 60, BlockKind.IN_SERVICE) for day in range(7))
    return SimVehicle(vehicle_id, name, "op", 4, home, f"driver-{name}", week)


def test_a_queued_call_moves_to_a_vehicle_that_becomes_free_near_it() -> None:
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=START, sink=sink, demand=NO_DEMAND)
    engine.submit(plan("S9", "S8"))  # V1 drives the whole line to S9 first
    engine.submit(plan("S1", "S2", requested_at=START + timedelta(minutes=1)))
    engine.advance_to(START + timedelta(minutes=2))
    first, second = sorted(sink.calls.values(), key=lambda c: c.requested_at)
    assert (first.vehicle_id, second.vehicle_id) == ("V1", "V1")
    assert second.status == CallStatus.ASSIGNED  # queued behind the trip to S9

    assert engine.add_or_update_vehicle(_all_day("V2", "DJ02", "S1"))  # parked at S1
    engine.advance_to(START + timedelta(minutes=4))  # the next re-planning has run

    moved = sink.calls[second.id]
    assert moved.vehicle_id == "V2"
    replanned = [
        e
        for e in sink.events
        if e.type == EventType.DISPATCH_ASSIGNED and e.params.get("replanned") == 1
    ]
    assert [(e.call_id, e.vehicle_id) for e in replanned] == [(second.id, "V2")]
    assert sink.calls[first.id].vehicle_id == "V1"  # on its way: never moved

    engine.advance_to(START + timedelta(hours=1))
    done = sink.calls[second.id]
    assert done.status == CallStatus.COMPLETED
    boarded = [e for e in sink.events if e.type == EventType.PASSENGER_BOARDED]
    assert {(e.call_id, e.vehicle_id) for e in boarded} >= {(second.id, "V2")}
    # V2 waits for the window the rider was promised when V1 took the call (D-194).
    assert done.pickup_window_from and done.pickup_window_until and done.picked_up_at
    assert done.pickup_window_from <= done.picked_up_at <= done.pickup_window_until


def test_a_call_the_vehicle_is_already_driving_to_is_not_moved() -> None:
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=START, sink=sink, demand=NO_DEMAND)
    engine.submit(plan("S5", "S6"))
    engine.advance_to(START + timedelta(minutes=1))
    (only,) = sink.calls.values()
    assert only.status == CallStatus.WAITING_PICKUP

    engine.add_or_update_vehicle(_all_day("V2", "DJ02", "S5"))
    engine.advance_to(START + timedelta(minutes=5))

    assert sink.calls[only.id].vehicle_id == "V1"


# ---------------------------------------------------------------- rebalancing


def test_an_idle_vehicle_moves_towards_expected_demand() -> None:
    world = replace(line_world(), hourly_profile=ALL_DAY_PROFILE)
    sink = ListSink()
    engine = Engine(world, seed=1, start=START, sink=sink, demand=DemandSettings(calls_per_day=1))
    engine.advance_to(START + timedelta(minutes=40))

    assert not sink.calls  # nobody called: the move is rebalancing only
    departed = [e for e in sink.events if e.type == EventType.VEHICLE_DEPARTED]
    assert len(departed) == 1
    assert departed[0].ts == START + timedelta(seconds=REBALANCE_S)  # idle since the start
    assert REBALANCE_S >= REBALANCE_IDLE_S
    # From the end of the line it goes as far towards the middle as it may drive (10 min).
    assert departed[0].params["next_stop"] == "S4"
    (state,) = engine.vehicle_states()
    assert state.next_stop_id is None and state.position == world.stops_by_id["S4"].position
    assert [trip.call_ids for trip in sink.trips] == [()]


def test_nothing_moves_while_no_calls_are_expected() -> None:
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=START, sink=sink, demand=NO_DEMAND)
    engine.advance_to(START + timedelta(hours=2))
    assert not sink.events

    night = ListSink()  # the standard profile has no calls from midnight to 05:00
    quiet = Engine(line_world(), seed=1, start=START, sink=night, demand=DemandSettings())
    quiet.advance_to(START + timedelta(hours=4))
    assert not [e for e in night.events if e.type == EventType.VEHICLE_DEPARTED]
