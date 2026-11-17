"""Riders' inquiries written by the simulation (Phase 8.4, FR-CS-04).

About three a day from riders of the demo region, in its language; questions about a ride
name the vehicle, stop and time of a ride of the last day; the same seed writes the same
inquiries; and inquiries never change what happens to calls and trips.
"""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.inquiries import ABOUT_A_RIDE, InquiryModel, RecentRide
from simulator.kinds import InquiryType
from simulator.records import ListSink
from tests.sim_helpers import demo_world
from tests.test_simulator_engine import line_world, plan, run

MONDAY = datetime(2026, 10, 5, tzinfo=UTC)
RIDE = RecentRide("p1", "DJ03", "DJ17", datetime(2026, 10, 5, 3, 5, tzinfo=UTC))


def _days(days: int, settings: DemandSettings | None = None) -> ListSink:
    sink = ListSink()
    engine = Engine(demo_world(), seed=7, start=MONDAY, sink=sink, demand=settings)
    engine.advance_to(MONDAY + timedelta(days=days))
    return sink


def test_a_ride_question_names_the_ride_in_the_region_language() -> None:
    model = InquiryModel(random.Random(3), "ko", "Asia/Seoul")

    drafts = [model.write([RIDE], ["p2"]) for _ in range(40)]

    about_rides = [d for d in drafts if d is not None and d.type in ABOUT_A_RIDE]
    assert about_rides and all(d.passenger_id == "p1" for d in about_rides)
    lost = [d for d in about_rides if d.type == InquiryType.LOST_ITEM]
    assert lost and all("DJ03" in d.body or "DJ17" in d.body for d in lost)
    assert any("12:05" in d.body for d in about_rides)  # 03:05 UTC = 12:05 in Seoul
    assert all(d.title and d.body for d in drafts if d is not None)


def test_without_rides_riders_ask_general_questions() -> None:
    model = InquiryModel(random.Random(3), "en", "UTC")

    drafts = [model.write([], ["p2"]) for _ in range(30)]

    assert {d.type for d in drafts if d is not None} <= {InquiryType.USAGE, InquiryType.OTHER}
    assert model.write([], []) is None  # no rider at all: nothing, never an error


def test_the_demo_region_gets_about_three_a_day_the_same_each_run() -> None:
    first = _days(10)
    second = _days(10)

    count = len(first.inquiries)
    assert 15 <= count <= 50  # about 3 a day (Poisson)
    assert [(i.id, i.title, i.body) for i in first.inquiries] == [
        (i.id, i.title, i.body) for i in second.inquiries
    ]
    assert {i.type for i in first.inquiries} >= {InquiryType.USAGE, InquiryType.LOST_ITEM}
    created = [i.created_at for i in first.inquiries]
    assert created == sorted(created) and created[0] >= MONDAY


def test_inquiries_change_nothing_else() -> None:
    quiet = _days(2, replace(DemandSettings(), inquiries_per_day=0))
    busy = _days(2)

    assert quiet.inquiries == [] and busy.inquiries
    assert quiet.call_updates == busy.call_updates
    assert quiet.trips == busy.trips


def test_a_world_without_a_language_gets_none() -> None:
    _, sink = run(line_world(), plan("S1", "S5"), hours=48)

    assert sink.trips and sink.inquiries == []
