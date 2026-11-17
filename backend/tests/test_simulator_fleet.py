"""Fleet changes while the simulation runs (Phase 5.3, FR-FLEET-04).

A vehicle taken out of service leaves the simulation and its calls end as cancelled by
the system; a new or re-activated vehicle joins and follows its schedule; re-adding a
vehicle never doubles its scheduled status changes. Operating rules changed while it runs
(Phase 8.1, FR-OPS-15) apply to new dispatch decisions, not to calls already assigned.
"""

from dataclasses import replace
from datetime import timedelta

from simulator.engine import CANCEL_NO_VEHICLE, CANCEL_VEHICLE_WITHDRAWN, Engine
from simulator.kinds import BlockKind, CallStatus, EventType, LiveStatus
from simulator.records import ListSink
from simulator.world import SimBlock, SimRules, SimVehicle
from tests.test_simulator_engine import NO_DEMAND, T0, line_world, plan, run


def test_a_removed_vehicle_drops_its_calls_and_stops_moving() -> None:
    engine, sink = run(line_world(), plan("S2", "S8"), hours=0.1)  # 6 min: rider on board
    trips_before = len(sink.trips)

    removed = engine.remove_vehicle("V1")
    engine.advance_to(T0 + timedelta(hours=3))

    assert removed and engine.vehicle_states() == [] and engine.vehicle_ids == []
    assert not engine.remove_vehicle("V1")  # already gone
    final = sink.call_updates[-1]
    assert (final.status, final.cancel_reason) == (
        CallStatus.CANCELLED_SYSTEM,
        CANCEL_VEHICLE_WITHDRAWN,
    )
    cancelled = sink.events[-1]
    assert cancelled.type == EventType.CALL_CANCELLED
    assert cancelled.params == {"vehicle": "DJ01", "by": "system", "reason": "vehicle_withdrawn"}
    assert len(sink.trips) == trips_before  # the interrupted leg is not a trip
    assert engine.active_calls() == []


def test_a_new_vehicle_joins_and_takes_calls() -> None:
    world = line_world()
    sink = ListSink()
    engine = Engine(world, seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    all_day = tuple(SimBlock(day, 0, 24 * 60, BlockKind.IN_SERVICE) for day in range(7))
    newcomer = SimVehicle("V2", "DJ02", "op", 4, "S9", None, all_day)

    engine.advance_to(T0 + timedelta(minutes=1))
    added = engine.add_or_update_vehicle(newcomer)
    engine.submit(plan("S8", "S9", requested_at=T0 + timedelta(minutes=2)))
    engine.advance_to(T0 + timedelta(hours=1))

    states = {state.vehicle_id: state for state in engine.vehicle_states()}
    assert added and set(states) == {"V1", "V2"}
    assert states["V2"].status == LiveStatus.IN_SERVICE
    assert sink.call_updates[-1].status == CallStatus.COMPLETED
    assert sink.call_updates[-1].vehicle_id == "V2"  # nearer to S8 than V1 at S0


def test_an_edit_renames_a_running_vehicle_without_moving_it() -> None:
    engine, sink = run(line_world(), hours=0.01)
    before = engine.vehicle_states()[0]

    added = engine.add_or_update_vehicle(
        SimVehicle("V1", "DJ01-R", "op", 6, "S5", "driver-1", line_world().vehicles[0].blocks)
    )
    after = engine.vehicle_states()[0]
    engine.submit(plan("S1", "S2", requested_at=engine.now))
    engine.advance_to(engine.now + timedelta(minutes=30))

    assert not added
    assert after.position == before.position  # still at S0, not moved to the new home stop
    assert {e.params["vehicle"] for e in sink.events if "vehicle" in e.params} == {"DJ01-R"}


def test_re_adding_a_vehicle_does_not_double_its_schedule() -> None:
    working_day = (
        SimBlock(0, 0, 600, BlockKind.IN_SERVICE),
        SimBlock(0, 600, 660, BlockKind.BREAK),
        SimBlock(0, 660, 1200, BlockKind.IN_SERVICE),
    )
    world = line_world(*working_day)
    plain = ListSink()
    twice = ListSink()
    first = Engine(world, seed=1, start=T0, sink=plain, demand=NO_DEMAND)
    second = Engine(world, seed=1, start=T0, sink=twice, demand=NO_DEMAND)

    second.advance_to(T0 + timedelta(minutes=1))
    second.remove_vehicle("V1")
    second.add_or_update_vehicle(replace(world.vehicles[0]))
    for engine in (first, second):
        engine.advance_to(T0 + timedelta(days=1))

    def changes(sink: ListSink) -> list[tuple[object, object]]:
        return [
            (event.ts, event.params.get("to"))
            for event in sink.events
            if event.type == EventType.VEHICLE_STATUS_CHANGED
        ]

    assert changes(twice) == changes(plain)
    assert len(changes(plain)) == 3  # break, back in service, off duty
    # Stale queue entries of the removed vehicle must not keep firing for the new one
    # (each would plan its own next check, and the duplicates would never go away).
    pending = [entry for entry in second._queue if entry[2:4] == ("status", "V1")]
    assert len(pending) == 1


def test_new_rules_apply_to_new_calls() -> None:
    """V1 waits at S0; a pickup at S9 (about 9 km) takes far longer than 5 minutes."""
    sink = ListSink()
    engine = Engine(line_world(), seed=1, start=T0, sink=sink, demand=NO_DEMAND)
    strict = SimRules(max_wait_s=300, max_detour_pct=50)

    engine.set_rules("op", strict)
    engine.submit(plan("S9", "S8", requested_at=T0 + timedelta(minutes=1)))
    engine.advance_to(T0 + timedelta(hours=1))

    final = sink.call_updates[-1]
    assert engine.rules_for("op") == strict and engine.rules_for("other") == SimRules()
    assert (final.status, final.cancel_reason) == (CallStatus.CANCELLED_SYSTEM, CANCEL_NO_VEHICLE)


def test_a_call_already_assigned_keeps_its_limits() -> None:
    engine, sink = run(line_world(), plan("S9", "S8"), hours=0.02)  # V1 drives to S9
    assert sink.call_updates[-1].status == CallStatus.WAITING_PICKUP

    engine.set_rules("op", SimRules(max_wait_s=300, max_detour_pct=0))
    engine.advance_to(T0 + timedelta(hours=2))

    assert sink.call_updates[-1].status == CallStatus.COMPLETED
