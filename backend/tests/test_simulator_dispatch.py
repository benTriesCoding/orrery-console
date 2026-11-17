"""Greedy insertion dispatch (Phase 4.4, FR-SIM-04).

A tiny made-up world: stops S0..S9 on a north-south line, about 1 km apart, plus one
stop FAR about 44 km away. At the planning speed (27.5 km/h) 1 km takes about 131 s.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from simulator.dispatch import (
    DWELL_S,
    CallLimits,
    NewCall,
    Planner,
    RouteStop,
    StopAction,
    VehicleSnapshot,
)
from simulator.geo import LatLng
from simulator.kinds import StopCallType
from simulator.world import SimPassenger, SimStop, World

T0 = datetime(2026, 10, 5, 0, 0, tzinfo=UTC)
STEP = 0.009  # degrees of latitude, about 1 km


def _stop(code: str, lat: float) -> SimStop:
    return SimStop(code, code, LatLng(lat, 127.35), StopCallType.BOTH)


WORLD = World(
    region_id="T",
    timezone="Asia/Seoul",
    stops=(*(_stop(f"S{i}", 36.35 + i * STEP) for i in range(10)), _stop("FAR", 36.75)),
    vehicles=(),
    passengers=(SimPassenger("p1", "T000001"),),
)
PLANNER = Planner(WORLD)
KM_S = PLANNER.direct_s("S0", "S1")  # seconds per km at the planning speed


def at_stop(vehicle_id: str, stop: str, **changes: object) -> VehicleSnapshot:
    """An empty vehicle with 15 seats waiting at `stop` at T0 (fields overridable)."""
    snapshot = VehicleSnapshot(
        vehicle_id=vehicle_id,
        capacity=15,
        position=WORLD.stops_by_id[stop].position,
        at_stop_id=stop,
        free_at=T0,
    )
    return replace(snapshot, **changes)  # type: ignore[arg-type]


def call(call_id: str, pickup: str, dropoff: str, **changes: object) -> NewCall:
    """A one-rider on-demand call requested at T0 under the demo rules (fields overridable)."""
    new = NewCall(
        call_id=call_id,
        pickup_stop_id=pickup,
        dropoff_stop_id=dropoff,
        party_size=1,
        earliest_pickup=T0,
        max_wait_s=3600,
        max_detour_pct=50,
    )
    return replace(new, **changes)  # type: ignore[arg-type]


def visits(route: tuple[RouteStop, ...]) -> list[str]:
    return [f"{v.action.value[0]}:{v.call_id}@{v.stop_id}" for v in route]


def test_planning_speed_gives_about_131_seconds_per_km() -> None:
    assert 130 < KM_S < 132


def test_an_empty_vehicle_drives_to_the_pickup_and_then_the_dropoff() -> None:
    assignment = PLANNER.assign([at_stop("v1", "S0")], call("c1", "S1", "S3"), {})

    assert assignment is not None
    assert assignment.vehicle_id == "v1"
    assert visits(assignment.route) == ["p:c1@S1", "d:c1@S3"]
    assert assignment.est_wait_s == pytest.approx(KM_S, abs=1)
    expected_dropoff = T0 + timedelta(seconds=3 * KM_S + DWELL_S)
    assert assignment.dropoff_eta == pytest.approx(expected_dropoff, abs=timedelta(seconds=2))


def test_the_vehicle_that_reaches_the_pickup_first_gets_the_call() -> None:
    far, near = at_stop("v1", "S0"), at_stop("v2", "S9")

    assignment = PLANNER.assign([far, near], call("c1", "S8", "S5"), {})

    assert assignment is not None and assignment.vehicle_id == "v2"


def test_ties_go_to_the_first_vehicle_in_the_list() -> None:
    assignment = PLANNER.assign(
        [at_stop("v1", "S0"), at_stop("v2", "S0")], call("c", "S2", "S4"), {}
    )

    assert assignment is not None and assignment.vehicle_id == "v1"


def test_a_full_vehicle_drops_off_before_it_picks_up() -> None:
    full = at_stop(
        "v1", "S1", capacity=2, onboard=2, route=(RouteStop("S9", "old", StopAction.DROPOFF, 2),)
    )
    limits = {"old": CallLimits(T0, T0, 10_000, picked_up_at=T0)}

    assignment = PLANNER.assign([full], call("c1", "S2", "S4"), limits)

    assert assignment is not None
    assert visits(assignment.route) == ["d:old@S9", "p:c1@S2", "d:c1@S4"]


def test_a_full_vehicle_without_time_to_drop_off_first_is_skipped() -> None:
    full = at_stop(
        "v1", "S1", capacity=2, onboard=2, route=(RouteStop("S9", "old", StopAction.DROPOFF, 2),)
    )
    limits = {"old": CallLimits(T0, T0, 10_000, picked_up_at=T0)}
    quick = call("c1", "S2", "S4", max_wait_s=600)  # no time for the 15 km round trip

    assert PLANNER.assign([full], quick, limits) is None
    other = PLANNER.assign([full, at_stop("v2", "S5")], quick, limits)
    assert other is not None and other.vehicle_id == "v2"


def test_a_party_larger_than_the_vehicle_is_never_assigned() -> None:
    small = at_stop("v1", "S0", capacity=2)

    assert PLANNER.assign([small], call("c1", "S1", "S2", party_size=3), {}) is None


def test_calls_going_the_same_way_are_pooled() -> None:
    first = call("c1", "S0", "S6")
    route = (
        RouteStop("S0", "c1", StopAction.PICKUP, 1),
        RouteStop("S6", "c1", StopAction.DROPOFF, 1),
    )
    vehicle = at_stop("v1", "S0", route=route)
    limits = {"c1": PLANNER.limits_for(first)}

    assignment = PLANNER.assign([vehicle], call("c2", "S2", "S4"), limits)

    assert assignment is not None
    assert visits(assignment.route) == ["p:c1@S0", "p:c2@S2", "d:c2@S4", "d:c1@S6"]


def test_an_insertion_that_breaks_a_riders_detour_limit_is_refused() -> None:
    # c1 is on board for a 1 km ride; going 8 km the other way first would be far too long.
    onboard = at_stop(
        "v1",
        "S5",
        onboard=1,
        route=(RouteStop("S6", "c1", StopAction.DROPOFF, 1),),
    )
    limits = {"c1": CallLimits(T0, T0, 1 * KM_S * 1.5 + DWELL_S, picked_up_at=T0)}

    assignment = PLANNER.assign([onboard], call("c2", "S0", "S1"), limits)

    # Only "drop c1 first, then fetch c2" respects c1's limit.
    assert assignment is not None
    assert visits(assignment.route) == ["d:c1@S6", "p:c2@S0", "d:c2@S1"]


def test_a_pickup_beyond_the_maximum_wait_is_refused() -> None:
    distant = at_stop("v1", "FAR")  # about 44 km away: well over an hour

    assert PLANNER.assign([distant], call("c1", "S0", "S2"), {}) is None
    assert PLANNER.assign([distant], call("c1", "S0", "S2", max_wait_s=4 * 3600), {}) is not None


def test_a_reservation_is_not_picked_up_before_its_time() -> None:
    later = T0 + timedelta(minutes=30)

    assignment = PLANNER.assign(
        [at_stop("v1", "S0")], call("c1", "S1", "S3", earliest_pickup=later), {}
    )

    assert assignment is not None
    assert assignment.pickup_eta == later
    assert assignment.est_wait_s == 0


def test_no_pickup_after_the_vehicle_stops_taking_calls() -> None:
    ending = at_stop("v1", "S0", accepts_pickups_until=T0 + timedelta(seconds=60))

    assert PLANNER.assign([ending], call("c1", "S3", "S5"), {}) is None
    assert PLANNER.assign([ending], call("c1", "S0", "S5"), {}) is not None  # picked up now


def test_new_stops_never_go_before_the_committed_ones() -> None:
    # Driving to S5 to pick up c1 (locked): the new call is only inserted after that stop.
    route = (
        RouteStop("S5", "c1", StopAction.PICKUP, 1),
        RouteStop("S9", "c1", StopAction.DROPOFF, 1),
    )
    moving = at_stop("v1", "S5", route=route, locked=1)
    limits = {"c1": CallLimits(T0, T0 + timedelta(hours=1), 10_000)}

    assignment = PLANNER.assign([moving], call("c2", "S6", "S8"), limits)

    assert assignment is not None
    assert visits(assignment.route)[0] == "p:c1@S5"


def test_limits_follow_the_operating_rules() -> None:
    limits = PLANNER.limits_for(call("c1", "S0", "S2", max_wait_s=600, max_detour_pct=50))

    assert limits.pickup_deadline == T0 + timedelta(seconds=600)
    assert limits.max_ride_s == pytest.approx(2 * KM_S * 1.5 + DWELL_S, abs=1)
