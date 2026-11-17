"""The simulation engine (Phase 4.5, FR-SIM-03..07).

Two kinds of tests:
- scripted scenarios on a small line world (one vehicle, calls submitted by hand),
  where every event can be checked exactly;
- one simulated day of the demo region, checked against the requirements document rules and rates.
"""

from collections import Counter, defaultdict
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import cache
from itertools import pairwise
from zoneinfo import ZoneInfo

import pytest

from simulator.demand import CallPlan, DemandSettings
from simulator.engine import Engine
from simulator.geo import LatLng, decode_polyline, distance_m
from simulator.kinds import (
    BlockKind,
    BookingType,
    CallChannel,
    CallStatus,
    EventType,
    LiveStatus,
    Outcome,
    StopCallType,
)
from simulator.records import ListSink, VehicleState
from simulator.world import SimBlock, SimPassenger, SimStop, SimVehicle, World
from tests.sim_helpers import demo_world, straight_world

T0 = datetime(2026, 10, 5, 1, 0, tzinfo=UTC)  # a Monday, 01:00 UTC
NO_DEMAND = DemandSettings(calls_per_day=0)

# ---------------------------------------------------------------- scripted scenarios


def line_world(*blocks: SimBlock) -> World:
    """Stops S0..S9 about 1 km apart; vehicle V1 (4 seats) parked at S0, in service all day."""
    stops = tuple(
        SimStop(f"S{i}", f"S{i}", LatLng(36.35 + i * 0.009, 127.35), StopCallType.BOTH)
        for i in range(10)
    )
    week = blocks or tuple(SimBlock(day, 0, 24 * 60, BlockKind.IN_SERVICE) for day in range(7))
    vehicle = SimVehicle("V1", "DJ01", "op", 4, "S0", "driver-1", tuple(week))
    return World("R", "UTC", stops, (vehicle,), (SimPassenger("p1", "R000001"),))


def plan(pickup: str, dropoff: str, **changes: object) -> CallPlan:
    """A one-rider on-demand call at T0 that will be served (fields overridable)."""
    call = CallPlan(
        requested_at=T0,
        passenger_id="p1",
        passenger_public_id="R000001",
        booking_type=BookingType.ON_DEMAND,
        channel=CallChannel.PHONE,
        reserved_for=None,
        pickup_stop_id=pickup,
        dropoff_stop_id=dropoff,
        party_size=1,
        outcome=Outcome.SERVED,
        rider_cancel_after_s=None,
    )
    return replace(call, **changes)  # type: ignore[arg-type]


def run(world: World, *plans: CallPlan, hours: float = 2) -> tuple[Engine, ListSink]:
    sink = ListSink()
    engine = Engine(world, seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    for item in plans:
        engine.submit(item)
    engine.advance_to(T0 + timedelta(hours=hours))
    return engine, sink


def kinds(sink: ListSink) -> list[str]:
    return [event.type.value for event in sink.events]


def test_a_served_call_goes_through_every_step() -> None:
    _, sink = run(line_world(), plan("S1", "S3"))

    assert kinds(sink) == [
        "call_created",
        "dispatch_assigned",
        "vehicle_departed",  # S0 -> S1
        "vehicle_arrived",
        "passenger_boarded",
        "vehicle_departed",  # S1 -> S3
        "vehicle_arrived",
        "passenger_alighted",
    ]
    (call,) = sink.calls.values()
    assert call.status == CallStatus.COMPLETED
    assert call.vehicle_id == "V1"
    assert call.picked_up_at is not None and call.dropped_off_at is not None
    assert T0 < call.picked_up_at < call.dropped_off_at
    statuses = [update.status for update in sink.call_updates]
    assert statuses == ["requested", "assigned", "waiting_pickup", "on_board", "completed"]
    empty_run, carrying = sink.trips
    assert (empty_run.from_stop_id, empty_run.to_stop_id, empty_run.call_ids) == ("S0", "S1", ())
    assert (carrying.from_stop_id, carrying.to_stop_id, carrying.call_ids) == (
        "S1",
        "S3",
        (call.id,),
    )
    assert carrying.distance_m == pytest.approx(2001, abs=5)
    boarded = next(e for e in sink.events if e.type == EventType.PASSENGER_BOARDED)
    assert boarded.passenger_ids == ("R000001",)
    assert boarded.params == {"vehicle": "DJ01", "party_size": 1, "stop": "S1"}


def test_a_rider_who_gives_up_is_cancelled_and_the_vehicle_stops_going() -> None:
    engine, sink = run(
        line_world(), plan("S9", "S7", outcome=Outcome.RIDER_CANCELS, rider_cancel_after_s=120)
    )

    (call,) = sink.calls.values()
    assert call.status == CallStatus.CANCELLED_RIDER
    assert call.cancel_reason == "rider_cancelled"
    cancelled = next(e for e in sink.events if e.type == EventType.CALL_CANCELLED)
    assert cancelled.ts == T0 + timedelta(seconds=120)
    assert cancelled.params["by"] == "rider"
    assert EventType.PASSENGER_BOARDED not in {e.type for e in sink.events}
    assert engine.active_calls() == []
    (state,) = engine.vehicle_states()
    assert state.assigned_waiting_count == 0 and state.planned_stop_ids == ()


def test_a_no_show_is_recorded_after_the_vehicle_waits_two_minutes() -> None:
    _, sink = run(line_world(), plan("S1", "S3", outcome=Outcome.NO_SHOW))

    arrived = next(e for e in sink.events if e.type == EventType.VEHICLE_ARRIVED)
    no_show = next(e for e in sink.events if e.type == EventType.NO_SHOW)
    call = sink.calls[no_show.call_id or ""]
    # The rider was due from the start of the pickup window (D-194), if that came later.
    assert call.pickup_window_from is not None
    assert no_show.ts == max(arrived.ts, call.pickup_window_from) + timedelta(seconds=120)
    assert call.status == CallStatus.NO_SHOW
    assert EventType.PASSENGER_BOARDED not in {e.type for e in sink.events}


def test_a_rejected_call_is_cancelled_by_the_system_at_once() -> None:
    _, sink = run(line_world(), plan("S1", "S3", outcome=Outcome.SYSTEM_REJECTS))

    (call,) = sink.calls.values()
    assert call.status == CallStatus.CANCELLED_SYSTEM
    assert call.cancel_reason == "no_vehicle_available"
    assert kinds(sink) == ["call_created", "call_cancelled"]


def test_without_a_vehicle_in_service_the_call_is_cancelled_after_30_minutes() -> None:
    on_break = line_world(SimBlock(0, 0, 24 * 60, BlockKind.BREAK))

    _, sink = run(on_break, plan("S1", "S3"))

    cancelled = next(e for e in sink.events if e.type == EventType.CALL_CANCELLED)
    assert cancelled.ts == T0 + timedelta(minutes=30)
    assert cancelled.params["by"] == "system"


def test_a_reservation_boards_at_its_reserved_time() -> None:
    reserved = T0 + timedelta(minutes=40)

    _, sink = run(
        line_world(),
        plan("S1", "S3", booking_type=BookingType.RESERVATION, reserved_for=reserved),
    )

    (call,) = sink.calls.values()
    assert call.status == CallStatus.COMPLETED
    assert call.picked_up_at == reserved
    assigned = next(e for e in sink.events if e.type == EventType.DISPATCH_ASSIGNED)
    assert assigned.ts == reserved - timedelta(minutes=20)  # dispatched 20 minutes ahead


def test_two_calls_going_the_same_way_share_the_vehicle() -> None:
    _, sink = run(line_world(), plan("S1", "S8"), plan("S2", "S6", requested_at=T0))

    assert all(call.status == CallStatus.COMPLETED for call in sink.calls.values())
    shared = [trip for trip in sink.trips if len(trip.call_ids) == 2]
    assert shared  # both riders were on board together for at least one leg


def test_a_vehicle_finishes_its_route_before_its_break_starts() -> None:
    blocks = tuple(
        SimBlock(day, start, end, kind)
        for day in range(7)
        for start, end, kind in ((0, 65, BlockKind.IN_SERVICE), (65, 24 * 60, BlockKind.BREAK))
    )  # in service until 01:05 UTC, then a break; the 9 km ride takes ~25 minutes

    engine, sink = run(line_world(*blocks), plan("S0", "S9"))

    alighted = next(e for e in sink.events if e.type == EventType.PASSENGER_ALIGHTED)
    change = next(e for e in sink.events if e.type == EventType.VEHICLE_STATUS_CHANGED)
    assert alighted.ts > T0 + timedelta(minutes=5)
    assert change.ts >= alighted.ts
    assert change.params == {"vehicle": "DJ01", "from": "in_service", "to": "on_break"}
    assert engine.vehicle_states()[0].status == LiveStatus.ON_BREAK


def test_vehicle_state_while_driving() -> None:
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    engine.submit(plan("S2", "S5"))

    engine.advance_to(T0 + timedelta(seconds=60))  # on the way from S0 to S2
    (state,) = engine.vehicle_states()

    assert state.status == LiveStatus.IN_SERVICE
    assert 36.35 < state.position.lat < 36.35 + 2 * 0.009
    assert 20 / 3.6 <= state.speed_mps <= 35 / 3.6
    assert state.heading_deg == pytest.approx(0, abs=0.1)  # due north
    assert state.next_stop_id == "S2"
    assert state.planned_stop_ids == ("S2", "S5")
    assert state.assigned_waiting_count == 1 and state.onboard_count == 0
    assert state.driver_id == "driver-1"


def test_the_engine_never_goes_back_in_time() -> None:
    engine = Engine(line_world(), seed=1, start=T0, sink=ListSink(), demand=NO_DEMAND)
    engine.advance_to(T0 + timedelta(minutes=5))

    with pytest.raises(ValueError):
        engine.advance_to(T0)
    with pytest.raises(ValueError):
        engine.submit(plan("S1", "S2"))  # requested at T0, now in the past


# ---------------------------------------------------------------- a whole demo day

SEOUL = ZoneInfo("Asia/Seoul")
DAY_START = datetime(2026, 10, 5, 0, 0, tzinfo=SEOUL).astimezone(UTC)  # Monday 00:00 local


@cache
def demo_day() -> tuple[Engine, ListSink]:
    """The demo region from Monday 00:00 to Tuesday 03:00 local (seed 42)."""
    sink = ListSink()
    engine = Engine(demo_world(), seed=42, start=DAY_START, sink=sink)
    engine.advance_to(DAY_START + timedelta(hours=10))
    _mid_day_states.extend(engine.vehicle_states())  # 10:00 local
    engine.advance_to(DAY_START + timedelta(hours=27))
    return engine, sink


_mid_day_states: list[VehicleState] = []


def test_demo_day_volume_and_outcomes() -> None:
    engine, sink = demo_day()
    calls = list(sink.calls.values())
    outcome = Counter(call.status for call in calls)
    n = len(calls)

    assert 120 <= n <= 180
    assert engine.active_calls() == []  # every call has finished by 03:00
    assert outcome[CallStatus.COMPLETED] / n >= 0.65
    assert 0.08 <= outcome[CallStatus.CANCELLED_RIDER] / n <= 0.22
    assert 0.02 <= outcome[CallStatus.CANCELLED_SYSTEM] / n <= 0.12
    assert outcome[CallStatus.NO_SHOW] / n <= 0.09


def test_demo_day_respects_the_rules() -> None:
    _, sink = demo_day()
    world = demo_world()
    capacity = {v.id: v.capacity for v in world.vehicles}

    assert [e.ts for e in sink.events] == sorted(e.ts for e in sink.events)
    for call in sink.calls.values():
        if call.status != CallStatus.COMPLETED:
            continue
        assert call.picked_up_at is not None and call.dropped_off_at is not None
        reference = call.reserved_for or call.requested_at
        assert call.picked_up_at >= reference
        assert call.picked_up_at - reference <= timedelta(hours=1, minutes=15)  # rule + slack
        assert call.dropped_off_at > call.picked_up_at

    onboard: dict[str, int] = defaultdict(int)
    for event in sink.events:
        party = int(event.params.get("party_size", 0) or 0)
        if event.type == EventType.PASSENGER_BOARDED:
            onboard[event.vehicle_id or ""] += party
            assert onboard[event.vehicle_id or ""] <= capacity[event.vehicle_id or ""]
        elif event.type == EventType.PASSENGER_ALIGHTED:
            onboard[event.vehicle_id or ""] -= party


def test_demo_day_trips_are_continuous_and_follow_the_roads() -> None:
    _, sink = demo_day()
    stops = demo_world().stops_by_id
    by_vehicle = defaultdict(list)
    for trip in sink.trips:
        by_vehicle[trip.vehicle_id].append(trip)
        hours = (trip.ended_at - trip.started_at).total_seconds() / 3600
        assert trip.from_stop_id != trip.to_stop_id
        assert 5 <= trip.distance_m / 1000 / hours <= 70  # 10-80 km/h roads, x0.85-1.2
        points = decode_polyline(trip.path or "")
        assert len(points) >= 2
        assert distance_m(points[0], stops[trip.from_stop_id].position) < 2  # 1e-5 degrees
        assert distance_m(points[-1], stops[trip.to_stop_id].position) < 2
        drawn = sum(distance_m(a, b) for a, b in pairwise(points))
        assert drawn == pytest.approx(trip.distance_m, rel=0.02, abs=5)

    assert len(by_vehicle) >= 6  # every scheduled vehicle drove
    for trips in by_vehicle.values():
        for previous, following in pairwise(trips):
            assert following.from_stop_id == previous.to_stop_id
            assert following.started_at >= previous.ended_at


def test_without_roads_trips_are_straight_at_20_to_35_kmh() -> None:
    sink = ListSink()
    engine = Engine(straight_world(), seed=42, start=DAY_START, sink=sink)
    engine.advance_to(DAY_START + timedelta(hours=12))
    assert sink.trips
    for trip in sink.trips:
        hours = (trip.ended_at - trip.started_at).total_seconds() / 3600
        assert 19.9 <= trip.distance_m / 1000 / hours <= 35.1
        assert len(decode_polyline(trip.path or "")) == 2


def test_demo_day_has_pooled_rides_and_status_changes() -> None:
    _, sink = demo_day()

    assert any(len(trip.call_ids) >= 2 for trip in sink.trips)
    changes = [e for e in sink.events if e.type == EventType.VEHICLE_STATUS_CHANGED]
    assert changes
    assert all(e.params["from"] != e.params["to"] for e in changes)


def test_demo_vehicles_at_ten_in_the_morning() -> None:
    demo_day()
    states = {state.vehicle_id: state for state in _mid_day_states}
    stops = demo_world().stops

    assert sum(s.status == LiveStatus.IN_SERVICE for s in states.values()) == 6
    assert states["DJ-T"].status == LiveStatus.OFFLINE
    lats = [stop.position.lat for stop in stops]
    lngs = [stop.position.lng for stop in stops]
    for state in states.values():
        assert min(lats) - 0.001 <= state.position.lat <= max(lats) + 0.001
        assert min(lngs) - 0.001 <= state.position.lng <= max(lngs) + 0.001
        assert 0 <= state.heading_deg < 360


@pytest.mark.parametrize("roads", [True, False])
def test_a_planned_path_runs_from_the_vehicle_through_its_stops(roads: bool) -> None:
    world = demo_world() if roads else straight_world()
    engine = Engine(world, seed=42, start=DAY_START, sink=ListSink())
    moment = DAY_START + timedelta(hours=8)
    states: list[VehicleState] = []
    while not any(len(s.planned_stop_ids) >= 2 for s in states):  # until a vehicle has plans
        moment += timedelta(minutes=2)
        assert moment < DAY_START + timedelta(hours=12)
        engine.advance_to(moment)
        states = [s for s in engine.vehicle_states() if s.planned_stop_ids]
    for state in states:
        found = engine.planned_path(state.vehicle_id)
        assert found is not None
        stop_ids, points = found
        assert stop_ids == state.planned_stop_ids
        assert points[0] == state.position
        last = world.stops_by_id[stop_ids[-1]].position
        assert distance_m(points[-1], last) < 0.01
        for stop_id in stop_ids:  # the path passes every planned stop
            position = world.stops_by_id[stop_id].position
            assert min(distance_m(p, position) for p in points) < 0.01
        if not roads:  # straight: the position, then the stops (the rest of the leg is one)
            assert len(points) == len(stop_ids) + 1
    parked = next(s for s in engine.vehicle_states() if not s.planned_stop_ids)
    assert engine.planned_path(parked.vehicle_id) == ((), (parked.position,))
    assert engine.planned_path("no-such-vehicle") is None
