"""Calls registered and cancelled by staff while the simulation runs (Phase 8.3, FR-CS-02/03).

A submitted call keeps the ID the console gave it and is served; estimate() tells what
dispatch would do without changing anything; cancel() ends an open call on the rider's
behalf, but not once the rider is on board.
"""

from datetime import timedelta

from simulator.engine import BY_STAFF, Engine
from simulator.kinds import CallStatus, EventType
from simulator.records import ListSink
from tests.test_simulator_engine import NO_DEMAND, T0, line_world, plan, run


def test_a_submitted_call_keeps_the_given_id_and_is_served() -> None:
    world = line_world()
    sink = ListSink()
    engine = Engine(world, seed=1, start=T0, sink=sink, demand=NO_DEMAND)

    engine.submit(
        plan("S2", "S5", passenger_id="new-rider", passenger_public_id="R000999"),
        call_id="console-call-1",
    )
    engine.advance_to(T0 + timedelta(hours=1))

    assert {update.id for update in sink.call_updates} == {"console-call-1"}
    assert sink.call_updates[-1].status == CallStatus.COMPLETED
    created = next(event for event in sink.events if event.type == EventType.CALL_CREATED)
    assert created.passenger_ids == ("R000999",)  # a rider new to the simulation


def test_an_estimate_changes_nothing() -> None:
    engine, sink = run(line_world(), hours=0.01)
    events = len(sink.events)

    found = engine.estimate("S3", "S6", 1)
    full = engine.estimate("S3", "S6", 5)  # more riders than V1's 4 seats

    assert found is not None and found.vehicle_id == "V1" and found.est_wait_s > 0
    assert full is None
    assert len(sink.events) == events and engine.active_calls() == []


def test_staff_cancel_an_open_call_but_not_once_on_board() -> None:
    engine, sink = run(line_world(), plan("S1", "S9"), hours=0.02)  # V1 on its way to S1
    (waiting,) = engine.active_calls()

    cancelled = engine.cancel(waiting.id, "rider_request")
    engine2, _ = run(line_world(), plan("S1", "S9"), hours=0.2)  # rider on board by now
    (riding,) = engine2.active_calls()

    assert cancelled is not None
    assert (cancelled.status, cancelled.cancel_reason) == (
        CallStatus.CANCELLED_RIDER,
        "rider_request",
    )
    event = sink.events[-1]
    assert event.type == EventType.CALL_CANCELLED and event.params["by"] == BY_STAFF
    assert engine.active_calls() == [] and engine.cancel(waiting.id, "again") is None
    assert riding.status == CallStatus.ON_BOARD and engine2.cancel(riding.id, "late") is None


def test_a_call_cancelled_right_after_submitting_is_created_then_cancelled() -> None:
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    engine.submit(plan("S2", "S5"), call_id="console-call-2")

    cancelled = engine.cancel("console-call-2", "duplicate")
    engine.advance_to(T0 + timedelta(hours=1))

    assert cancelled is not None and cancelled.status == CallStatus.CANCELLED_RIDER
    assert [update.status for update in sink.call_updates] == [
        CallStatus.REQUESTED,
        CallStatus.CANCELLED_RIDER,
    ]
    assert [event.type for event in sink.events] == [
        EventType.CALL_CREATED,
        EventType.CALL_CANCELLED,
    ]
