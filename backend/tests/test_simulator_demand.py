"""Demand model (Phase 4.2, FR-SIM-03, FR-SIM-06) and the simulator's world description."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.schemas import enums as api
from simulator import kinds
from simulator.demand import HOURLY_PROFILE, CallPlan, DemandModel
from simulator.geo import distance_m
from simulator.rng import RandomStreams
from simulator.world import SimBlock, hhmm_to_minutes
from tests.sim_helpers import demo_world

SEOUL = ZoneInfo("Asia/Seoul")
# Monday 2026-10-05 00:00 in Seoul
WEEK_START = datetime(2026, 10, 5, tzinfo=SEOUL).astimezone(UTC)


def _model(seed: int = 42) -> DemandModel:
    return DemandModel(demo_world(), RandomStreams(seed).stream("demand"))


def _arrivals(model: DemandModel, start: datetime, end: datetime) -> list[datetime]:
    times = []
    moment = model.next_arrival(start)
    while moment < end:
        times.append(moment)
        moment = model.next_arrival(moment)
    return times


def _plans(count: int, seed: int = 42) -> list[CallPlan]:
    """`count` calls spread over the service day (08:00-18:00 local for 4000 calls)."""
    model = _model(seed)
    at = WEEK_START + timedelta(hours=8)
    return [model.plan_call(at + timedelta(seconds=9 * i)) for i in range(count)]


# ---------------------------------------------------------------- arrivals


def test_rate_follows_the_daily_profile() -> None:
    model = _model()

    def rate(hour: int) -> float:
        return model.rate_per_hour(WEEK_START + timedelta(hours=hour, minutes=30))

    assert rate(3) == 0 and rate(23) == 0  # no service at night
    assert rate(8) > rate(13) and rate(18) > rate(13)  # morning and evening peaks
    assert sum(rate(hour) for hour in range(24)) == pytest.approx(150)
    assert len(HOURLY_PROFILE) == 24


def test_about_150_calls_per_day_with_peaks_and_none_at_night() -> None:
    times = _arrivals(_model(), WEEK_START, WEEK_START + timedelta(days=7))
    hours = Counter(t.astimezone(SEOUL).hour for t in times)

    assert 135 <= len(times) / 7 <= 165
    assert all(hours[h] == 0 for h in (0, 1, 2, 3, 4, 5, 22, 23))
    assert hours[8] > 1.5 * hours[13]
    assert hours[18] > 1.5 * hours[13]
    assert times == sorted(times)


def test_arrivals_are_reproducible_for_a_seed() -> None:
    end = WEEK_START + timedelta(days=1)

    first = _arrivals(_model(7), WEEK_START, end)

    assert first == _arrivals(_model(7), WEEK_START, end)
    assert first != _arrivals(_model(8), WEEK_START, end)


# ---------------------------------------------------------------- call contents


def test_party_sizes_reservations_channels_and_outcomes_have_the_right_shares() -> None:
    plans = _plans(4000)
    n = len(plans)
    sizes = Counter(plan.party_size for plan in plans)
    outcomes = Counter(plan.outcome for plan in plans)

    assert sizes[1] / n == pytest.approx(0.80, abs=0.025)
    assert sizes[2] / n == pytest.approx(0.15, abs=0.02)
    assert sizes[3] / n == pytest.approx(0.05, abs=0.015)
    reservations = sum(plan.booking_type == kinds.BookingType.RESERVATION for plan in plans)
    assert reservations / n == pytest.approx(0.10, abs=0.02)
    phone = sum(plan.channel == kinds.CallChannel.PHONE for plan in plans)
    assert phone / n == pytest.approx(0.15, abs=0.02)
    assert outcomes[kinds.Outcome.RIDER_CANCELS] / n == pytest.approx(0.15, abs=0.02)
    assert outcomes[kinds.Outcome.SYSTEM_REJECTS] / n == pytest.approx(0.05, abs=0.015)
    assert outcomes[kinds.Outcome.NO_SHOW] / n == pytest.approx(0.04, abs=0.015)


def test_every_call_is_valid() -> None:
    world = demo_world()
    stops = world.stops_by_id
    passengers = {p.id for p in world.passengers}

    for plan in _plans(1000):
        pickup, dropoff = stops[plan.pickup_stop_id], stops[plan.dropoff_stop_id]
        is_reservation = plan.booking_type == kinds.BookingType.RESERVATION
        assert pickup.active and dropoff.active
        assert pickup.serves(is_reservation)
        assert distance_m(pickup.position, dropoff.position) >= 800
        assert plan.passenger_id in passengers
        assert (plan.reserved_for is not None) == is_reservation
        if plan.reserved_for is not None:
            lead = plan.reserved_for - plan.requested_at
            assert timedelta(minutes=29) <= lead <= timedelta(minutes=120)
            assert 6 <= plan.reserved_for.astimezone(SEOUL).hour < 22
        if plan.outcome == kinds.Outcome.RIDER_CANCELS:
            assert plan.rider_cancel_after_s is not None
            assert 60 <= plan.rider_cancel_after_s <= 240
        else:
            assert plan.rider_cancel_after_s is None


def test_late_evening_bookings_are_never_reservations_after_service_ends() -> None:
    model = _model()
    late = WEEK_START + timedelta(hours=21, minutes=30)  # 21:30 local

    plans = [model.plan_call(late) for _ in range(300)]

    assert all(plan.reserved_for is None for plan in plans)


def test_call_contents_are_reproducible_for_a_seed() -> None:
    assert _plans(50, seed=3) == _plans(50, seed=3)
    assert _plans(50, seed=3) != _plans(50, seed=4)


# ---------------------------------------------------------------- world


def test_demo_world_matches_the_seed() -> None:
    world = demo_world()

    assert world.timezone == "Asia/Seoul"
    assert len(world.stops) == 40
    assert len(world.active_stops) == 39  # one seeded stop is inactive
    assert [v.name for v in world.vehicles] == [f"DJ0{i}" for i in range(1, 7)] + ["DJ-T"]
    assert world.vehicles[-1].blocks == ()  # the test vehicle has no schedule
    assert all(v.home_stop_id in world.stops_by_id for v in world.vehicles)
    assert len(world.passengers) == 300
    assert world.rules_for("hanbit-transit").max_wait_s == 3600
    assert world.rules_for("hanbit-transit").max_detour_pct == 50


def test_schedule_times() -> None:
    assert hhmm_to_minutes("06:30") == 390
    assert hhmm_to_minutes("25:00") == 1500
    block = SimBlock.from_hhmm(0, "06:00", "06:30", "prep_wrapup")
    assert (block.start_min, block.end_min, block.kind) == (360, 390, kinds.BlockKind.PREP_WRAPUP)
    for bad in ("30:00", "12:60"):
        with pytest.raises(ValueError):
            hhmm_to_minutes(bad)


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        (kinds.StopCallType, api.StopCallType),
        (kinds.BookingType, api.BookingType),
        (kinds.CallChannel, api.CallChannel),
        (kinds.CallStatus, api.CallStatus),
        (kinds.EventType, api.EventType),
        (kinds.LiveStatus, api.LiveStatus),
        (kinds.BlockKind, api.ScheduleBlockKind),
        (kinds.InquiryType, api.InquiryType),
    ],
)
def test_simulator_values_match_the_api_enums(ours: type, theirs: type) -> None:
    assert {member.value for member in ours} == {member.value for member in theirs}
