"""Service suspensions in the simulation (Phase 11.6, FR-ADM-02): simulator/suspensions.py."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.kinds import BookingType
from simulator.records import ListSink
from simulator.suspensions import SimSuspension, booking_types_for
from tests.sim_helpers import demo_world

T0 = datetime(2026, 10, 5, 0, 0, tzinfo=UTC)  # Monday 09:00 in Seoul
SEOUL = ZoneInfo("Asia/Seoul")
MONDAY = date(2026, 10, 5)
BOTH = booking_types_for("all_service")


def _suspension(**fields: object) -> SimSuspension:
    values: dict[str, object] = {
        "id": "s1",
        "title": "Festival",
        "booking_types": BOTH,
        "date_from": MONDAY,
        "date_to": MONDAY,
    }
    values.update(fields)
    return SimSuspension(**values)  # type: ignore[arg-type]


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SEOUL)


def test_dates_weekdays_and_a_window_past_midnight() -> None:
    all_day = _suspension(date_to=MONDAY + timedelta(days=6), weekdays=frozenset({0, 2}))
    night = _suspension(start_min=22 * 60, end_min=26 * 60)  # Monday 22:00 to Tuesday 02:00

    assert all_day.covers(_local(MONDAY, 0))
    assert not all_day.covers(_local(MONDAY + timedelta(days=1), 12))  # Tuesday
    assert all_day.covers(_local(MONDAY + timedelta(days=2), 23, 59))  # Wednesday
    assert not all_day.covers(_local(MONDAY + timedelta(days=7), 12))  # after date_to
    assert not night.covers(_local(MONDAY, 21, 59))
    assert night.covers(_local(MONDAY, 22))
    assert night.covers(_local(MONDAY + timedelta(days=1), 1, 59))  # still Monday's service day
    assert not night.covers(_local(MONDAY + timedelta(days=1), 2))
    assert booking_types_for("reservation") == frozenset({BookingType.RESERVATION})


def test_no_call_starts_or_ends_at_a_suspended_stop() -> None:
    world = demo_world()
    first, second, *rest = world.stops
    world = replace(world, stops=(first, replace(second, area_id="area-1"), *rest))
    sink = ListSink()
    engine = Engine(world, seed=7, start=T0, sink=sink, demand=DemandSettings(calls_per_day=600))
    engine.set_suspensions(
        (
            _suspension(stop_ids=frozenset({first.id})),
            _suspension(id="s2", area_ids=frozenset({"area-1"})),
        )
    )

    engine.advance_to(T0 + timedelta(hours=4))

    used = {c.pickup_stop_id for c in sink.calls.values()} | {
        c.dropoff_stop_id for c in sink.calls.values()
    }
    assert len(sink.calls) > 50
    assert first.id not in used and second.id not in used
    assert engine.stop_suspension(first.id, BookingType.ON_DEMAND, T0) is not None


def test_a_suspended_vehicle_takes_no_new_calls_and_the_whole_region_none_at_all() -> None:
    world = demo_world()
    stopped = world.vehicles[0].id
    sink = ListSink()
    engine = Engine(world, seed=7, start=T0, sink=sink, demand=DemandSettings(calls_per_day=600))
    engine.set_suspensions((_suspension(vehicle_ids=frozenset({stopped})),))
    engine.advance_to(T0 + timedelta(hours=3))
    served = {call.vehicle_id for call in sink.calls.values()}
    assert stopped not in served and len(served) > 1

    engine.set_suspensions((_suspension(whole_region=True),))
    before = len(sink.calls)
    engine.advance_to(T0 + timedelta(hours=6))
    assert len(sink.calls) == before  # no new call in the whole region


def test_only_the_suspended_booking_type_stops() -> None:
    world = demo_world()
    sink = ListSink()
    engine = Engine(world, seed=7, start=T0, sink=sink, demand=DemandSettings(calls_per_day=600))
    only_reservations = booking_types_for("reservation")
    engine.set_suspensions((_suspension(whole_region=True, booking_types=only_reservations),))

    engine.advance_to(T0 + timedelta(hours=4))

    kinds = {call.booking_type for call in sink.calls.values()}
    assert kinds == {BookingType.ON_DEMAND}
