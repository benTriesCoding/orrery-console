"""Booking (PLAN 13.4, D-194): the pickup window a rider is offered, accepting or declining
it, and reservations checked when booked.

The planner tests use the line of stops S0..S9 (about 1 km apart) from
test_simulator_dispatch.py; the engine tests the same line in test_simulator_engine.py.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from simulator.demand import CallPlan, DemandSettings
from simulator.dispatch import QUOTE_WINDOW_S, quote_window
from simulator.engine import (
    CANCEL_QUOTE_DECLINED,
    CANCEL_RESERVATION_FULL,
    RESERVATION_SEAT_SHARE,
    Engine,
)
from simulator.kinds import BlockKind, BookingType, CallStatus, EventType
from simulator.records import ListSink
from simulator.world import SimBlock
from tests.test_simulator_dispatch import KM_S, PLANNER, at_stop, call
from tests.test_simulator_dispatch import T0 as MIDNIGHT
from tests.test_simulator_engine import NO_DEMAND, T0, line_world, plan, run

# ---------------------------------------------------------------- the window


def test_the_window_starts_at_the_minute_of_the_planned_pickup_and_lasts_ten_minutes() -> None:
    eta = T0 + timedelta(minutes=7, seconds=42)

    start, until = quote_window(eta)

    assert start == T0 + timedelta(minutes=7)
    assert until == start + timedelta(seconds=QUOTE_WINDOW_S) == T0 + timedelta(minutes=17)
    assert start <= eta <= until


def test_a_window_narrows_the_rules_and_never_widens_them() -> None:
    window = (MIDNIGHT + timedelta(minutes=20), MIDNIGHT + timedelta(minutes=30))

    plain = PLANNER.limits_for(call("c", "S1", "S2"))
    promised = PLANNER.limits_for(call("c", "S1", "S2", pickup_window=window))
    tight = PLANNER.limits_for(call("c", "S1", "S2", pickup_window=window, max_wait_s=25 * 60))

    assert (plain.earliest_pickup, plain.pickup_deadline) == (
        MIDNIGHT,
        MIDNIGHT + timedelta(hours=1),
    )
    assert (promised.earliest_pickup, promised.pickup_deadline) == window
    assert tight.pickup_deadline == MIDNIGHT + timedelta(minutes=25)  # the rule is stricter


def test_waiting_for_a_window_costs_nothing_at_the_end_of_a_route() -> None:
    later = (MIDNIGHT + timedelta(minutes=20), MIDNIGHT + timedelta(minutes=30))
    idle = at_stop("idle", "S1")

    found = PLANNER.best_insertion(idle, call("c", "S1", "S2", pickup_window=later), {})

    assert found is not None
    assignment, score = found
    assert assignment.pickup_eta == later[0]  # it waits for the rider...
    # ...but the score is only the drive to the drop-off: the vehicle was idle anyway.
    assert score == pytest.approx(KM_S + 45, abs=1)


# ---------------------------------------------------------------- on-demand calls


def test_an_on_demand_call_is_offered_a_window_and_picked_up_within_it() -> None:
    _, sink = run(line_world(), plan("S3", "S5"))

    (done,) = sink.calls.values()
    assert done.status == CallStatus.COMPLETED
    assert done.pickup_window_from is not None and done.pickup_window_until is not None
    assert done.pickup_window_until - done.pickup_window_from == timedelta(seconds=QUOTE_WINDOW_S)
    assert done.pickup_window_from >= T0.replace(second=0)
    assert done.picked_up_at is not None
    assert done.pickup_window_from <= done.picked_up_at <= done.pickup_window_until


def test_a_rider_declines_a_window_that_starts_too_late() -> None:
    # V1 waits at S0; S9 is about 9 km away, so the window starts some 20 minutes out.
    engine, sink = run(line_world(), plan("S9", "S8", patience_s=10 * 60))

    (declined,) = sink.calls.values()
    assert declined.status == CallStatus.CANCELLED_RIDER
    assert declined.cancel_reason == CANCEL_QUOTE_DECLINED
    assert declined.vehicle_id is None and declined.pickup_window_from is not None
    (event,) = [e for e in sink.events if e.type == EventType.CALL_CANCELLED]
    assert event.params["by"] == "rider" and event.params["reason"] == CANCEL_QUOTE_DECLINED
    wait = event.params["est_wait_s"]
    assert isinstance(wait, int) and wait > 10 * 60
    assert EventType.DISPATCH_ASSIGNED not in {e.type for e in sink.events}
    (state,) = engine.vehicle_states()
    assert state.planned_stop_ids == ()


def test_a_patient_rider_accepts_the_same_window() -> None:
    _, sink = run(line_world(), plan("S9", "S8", patience_s=40 * 60))

    (done,) = sink.calls.values()
    assert done.status == CallStatus.COMPLETED


def test_riders_of_the_demand_model_have_a_patience_in_its_range() -> None:
    settings = DemandSettings()
    engine = Engine(line_world(), seed=3, start=T0, sink=ListSink(), demand=settings)
    low, high = settings.quote_patience_min
    patience = {engine._with_patience(plan("S1", "S2")).patience_s for _ in range(200)}
    reservation = engine._with_patience(plan("S1", "S2", reserved_for=T0 + timedelta(hours=1)))

    assert patience <= {60 * minutes for minutes in range(low, high + 1)} and len(patience) > 10
    assert reservation.patience_s is None  # a reservation's window is its own time


# ---------------------------------------------------------------- reservations


def _reservation(at_minutes: int, party_size: int = 1) -> CallPlan:
    return plan(
        "S1",
        "S3",
        booking_type=BookingType.RESERVATION,
        reserved_for=T0 + timedelta(minutes=at_minutes),
        party_size=party_size,
    )


def test_a_booked_reservation_is_offered_ten_minutes_from_its_time() -> None:
    _, sink = run(line_world(), _reservation(60))

    (done,) = sink.calls.values()
    assert done.status == CallStatus.COMPLETED
    assert done.pickup_window_from == T0 + timedelta(minutes=60)
    assert done.pickup_window_until == T0 + timedelta(minutes=70)
    assert done.picked_up_at == T0 + timedelta(minutes=60)


def test_a_reservation_without_a_vehicle_in_service_at_its_time_is_refused() -> None:
    # V1 is in service only from 01:00 to 02:00 on Mondays.
    world = line_world(SimBlock(0, 60, 120, BlockKind.IN_SERVICE))
    _, sink = run(world, _reservation(90))

    (refused,) = sink.calls.values()
    assert refused.status == CallStatus.CANCELLED_SYSTEM
    assert refused.cancel_reason == CANCEL_RESERVATION_FULL
    assert refused.pickup_window_from is None
    called = [e.type for e in sink.events if e.call_id == refused.id]
    assert called == [EventType.CALL_CREATED, EventType.CALL_CANCELLED]


def test_reservations_take_at_most_half_the_seats_of_a_half_hour() -> None:
    seats = 4 * RESERVATION_SEAT_SHARE  # one vehicle with 4 seats: 2 riders per half hour
    assert seats == 2
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    for minutes in (60, 65, 75, 95):  # 01:00-01:30 holds the first three, 01:30-02:00 the last
        engine.submit(replace(_reservation(minutes), requested_at=T0))
    engine.advance_to(T0 + timedelta(seconds=1))

    statuses = {c.reserved_for: c.status for c in sink.calls.values()}
    assert engine.reservation_open(T0 + timedelta(minutes=80), 1) is False
    assert engine.reservation_open(T0 + timedelta(minutes=100), 1) is True
    assert engine.reservation_open(T0 + timedelta(minutes=100), 2) is False
    assert [statuses[T0 + timedelta(minutes=m)] for m in (60, 65, 75, 95)] == [
        CallStatus.REQUESTED,
        CallStatus.REQUESTED,
        CallStatus.CANCELLED_SYSTEM,
        CallStatus.REQUESTED,
    ]
