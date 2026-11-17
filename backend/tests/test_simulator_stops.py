"""Stops changed while the simulation runs (Phase 11.3, FR-MAP-07): Engine.set_stops."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.records import ListSink
from tests.sim_helpers import demo_world, random_world

T0 = datetime(2026, 10, 5, 0, 0, tzinfo=UTC)  # Monday 09:00 in Seoul


@pytest.mark.parametrize(
    ("personas", "per_day", "hours"),
    [(False, 600, 4), (True, 600, 4)],
    ids=["random", "personas"],
)
def test_new_calls_use_the_new_stops_and_never_an_inactive_one(
    personas: bool, per_day: int, hours: int
) -> None:
    # Personas reach a new stop only on errands (one outing in ten, D-195): see
    # test_simulator_personas.py; here only that the inactive stop is never used.
    world = demo_world() if personas else random_world()
    sink = ListSink()
    demand = DemandSettings(calls_per_day=per_day)
    engine = Engine(world, seed=7, start=T0, sink=sink, demand=demand)
    engine.advance_to(T0 + timedelta(hours=1))
    first, *rest = world.stops
    closed = replace(first, active=False)
    added = replace(rest[0], id="new-stop", code="DJ99")
    known = set(sink.calls)

    assert engine.set_stops((closed, *rest, added))
    engine.advance_to(T0 + timedelta(hours=hours))

    new_calls = [call for call_id, call in sink.calls.items() if call_id not in known]
    used = {c.pickup_stop_id for c in new_calls} | {c.dropoff_stop_id for c in new_calls}
    assert len(new_calls) > 50
    assert first.id not in used
    assert personas or "new-stop" in used


def test_too_few_active_stops_are_refused() -> None:
    world = demo_world()
    engine = Engine(world, seed=7, start=T0, sink=ListSink())
    one_left = (world.stops[0], *(replace(stop, active=False) for stop in world.stops[1:]))

    assert not engine.set_stops(one_left)
    engine.advance_to(T0 + timedelta(hours=1))  # still runs on the old stops
