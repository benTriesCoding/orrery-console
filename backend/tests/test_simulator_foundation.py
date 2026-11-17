"""Simulator building blocks: clock, random streams and IDs, geometry (Phase 4.1)."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from simulator.clock import SimClock, check_speed
from simulator.geo import (
    LatLng,
    bearing_deg,
    decode_polyline,
    distance_m,
    encode_polyline,
    interpolate,
    kmh_to_mps,
)
from simulator.rng import IdFactory, RandomStreams, derive_seed

START = datetime(2026, 10, 9, 0, 0, tzinfo=UTC)


class FakeWall:
    """Real seconds that only move when the test says so."""

    def __init__(self) -> None:
        self.seconds = 1000.0

    def __call__(self) -> float:
        return self.seconds


# ---------------------------------------------------------------- clock


def test_clock_runs_speed_times_faster_than_the_wall_clock() -> None:
    wall = FakeWall()
    clock = SimClock(START, speed=10, wall=wall)

    wall.seconds += 6

    assert clock.now() == START + timedelta(seconds=60)


def test_pause_freezes_time_and_resume_continues_without_a_jump() -> None:
    wall = FakeWall()
    clock = SimClock(START, speed=2, wall=wall)
    wall.seconds += 5  # 10 simulated seconds

    clock.pause()
    wall.seconds += 100
    paused_at = clock.now()
    clock.resume()
    wall.seconds += 1

    assert paused_at == START + timedelta(seconds=10)
    assert clock.now() == START + timedelta(seconds=12)
    assert clock.wall_seconds_until(START + timedelta(seconds=20)) == 4


def test_changing_speed_keeps_simulated_time_continuous() -> None:
    wall = FakeWall()
    clock = SimClock(START, speed=1, wall=wall)
    wall.seconds += 30

    clock.set_speed(60)
    wall.seconds += 1

    assert clock.now() == START + timedelta(seconds=90)


def test_reset_jumps_to_a_new_moment() -> None:
    wall = FakeWall()
    clock = SimClock(START, speed=5, wall=wall)
    later = START + timedelta(days=3)

    clock.reset(later)
    wall.seconds += 2

    assert clock.now() == later + timedelta(seconds=10)


@pytest.mark.parametrize("speed", [0, 0.5, 61, -1])
def test_speed_outside_1x_to_60x_is_rejected(speed: float) -> None:
    with pytest.raises(ValueError):
        check_speed(speed)
    with pytest.raises(ValueError):
        SimClock(START, speed=speed)


def test_clock_refuses_naive_datetimes() -> None:
    with pytest.raises(ValueError):
        SimClock(datetime(2026, 10, 9))


def test_wall_seconds_until_is_none_while_paused_and_zero_when_past() -> None:
    clock = SimClock(START, speed=1, wall=FakeWall())

    assert clock.wall_seconds_until(START - timedelta(seconds=5)) == 0
    clock.pause()
    assert clock.wall_seconds_until(START + timedelta(seconds=5)) is None


# ---------------------------------------------------------------- random streams and IDs


def test_same_seed_gives_the_same_numbers() -> None:
    first = RandomStreams(42).stream("demand")
    second = RandomStreams(42).stream("demand")

    assert [first.random() for _ in range(5)] == [second.random() for _ in range(5)]
    assert derive_seed(42, "demand") == derive_seed(42, "demand")


def test_streams_are_independent_of_each_other() -> None:
    a = RandomStreams(42)
    b = RandomStreams(42)
    for _ in range(100):
        a.stream("movement").random()  # extra draws in another stream...

    # ...do not change what the demand stream produces.
    assert a.stream("demand").random() == b.stream("demand").random()


def test_different_seeds_or_names_give_different_numbers() -> None:
    demand = RandomStreams(42).stream("demand").random()

    assert demand != RandomStreams(43).stream("demand").random()
    assert demand != RandomStreams(42).stream("other").random()


def test_ids_are_unique_and_reproducible() -> None:
    first = IdFactory(42, "run-a")
    second = IdFactory(42, "run-a")

    ids = [first.new("call") for _ in range(3)] + [first.new("trip")]

    assert len(set(ids)) == 4
    assert ids == [second.new("call") for _ in range(3)] + [second.new("trip")]
    assert IdFactory(42, "run-b").new("call") != ids[0]  # a new run never reuses IDs


# ---------------------------------------------------------------- geometry

NORTH = LatLng(36.38, 127.35)


def test_distance_of_one_hundredth_degree_of_latitude() -> None:
    assert distance_m(NORTH, LatLng(36.39, 127.35)) == pytest.approx(1111.95, abs=0.5)
    assert distance_m(NORTH, NORTH) == 0


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (LatLng(36.39, 127.35), 0),
        (LatLng(36.38, 127.36), 90),
        (LatLng(36.37, 127.35), 180),
        (LatLng(36.38, 127.34), 270),
    ],
)
def test_bearing_points_the_right_way(target: LatLng, expected: float) -> None:
    heading = bearing_deg(NORTH, target)

    assert 0 <= heading < 360
    assert heading == pytest.approx(expected, abs=0.01)


def test_bearing_of_a_point_to_itself_is_zero() -> None:
    assert bearing_deg(NORTH, NORTH) == 0


def test_interpolate_and_clamp() -> None:
    end = LatLng(36.40, 127.37)

    assert interpolate(NORTH, end, 0.5) == pytest.approx(LatLng(36.39, 127.36))
    assert interpolate(NORTH, end, -1) == NORTH
    assert interpolate(NORTH, end, 2) == end


def test_kmh_to_mps() -> None:
    assert kmh_to_mps(36) == pytest.approx(10)


def test_polyline_matches_the_published_example_and_round_trips() -> None:
    points = [LatLng(38.5, -120.2), LatLng(40.7, -120.95), LatLng(43.252, -126.453)]

    encoded = encode_polyline(points)

    assert encoded == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert decode_polyline(encoded) == pytest.approx(points)
    assert encode_polyline([]) == ""


# ---------------------------------------------------------------- D-005


def test_simulator_imports_only_the_standard_library_and_itself() -> None:
    folder = Path(__file__).resolve().parents[1] / "simulator"
    allowed_outside = {
        "__future__",
        "argparse",
        "asyncio",
        "bisect",
        "collections",
        "dataclasses",
        "datetime",
        "enum",
        "hashlib",
        "heapq",
        "itertools",
        "json",
        "math",
        "pathlib",
        "random",
        "sys",
        "time",
        "typing",
        "uuid",
        "zoneinfo",
    }
    for path in folder.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = {node.module.split(".")[0]}
            else:
                continue
            assert roots <= allowed_outside | {"simulator"}, (path.name, roots)
