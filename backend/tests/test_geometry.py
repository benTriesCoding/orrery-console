"""Service-area polygon checks (Phase 11.2, FR-MAP-03; app/core/geometry.py)."""

import math

import pytest

from app.core.geometry import MAX_POSITIONS, crosses_itself, problems
from app.schemas.common import GeoMultiPolygon, GeoPolygon, Position

SQUARE: list[Position] = [(127.0, 36.0), (127.1, 36.0), (127.1, 36.1), (127.0, 36.1), (127.0, 36.0)]
HOLE: list[Position] = [(127.02, 36.02), (127.04, 36.02), (127.04, 36.04), (127.02, 36.02)]


def polygon(*rings: list[Position]) -> GeoPolygon:
    return GeoPolygon(type="Polygon", coordinates=list(rings))


def code(geometry: GeoPolygon | GeoMultiPolygon) -> str | None:
    problem = problems(geometry)
    return problem.code if problem else None


def test_good_polygons_pass() -> None:
    assert problems(polygon(SQUARE)) is None
    assert problems(polygon(SQUARE, HOLE)) is None  # holes may touch nothing
    two = GeoMultiPolygon(
        type="MultiPolygon",
        coordinates=[[SQUARE], [[(lng + 1, lat) for lng, lat in SQUARE]]],
    )
    assert problems(two) is None


@pytest.mark.parametrize(
    ("ring", "expected"),
    [
        ([(0.0, 0.0), (1.0, 0.0), (0.0, 0.0)], "ring_too_short"),
        (SQUARE[:-1], "ring_not_closed"),
        ([(0.0, 0.0), (181.0, 0.0), (0.0, 1.0), (0.0, 0.0)], "position_range"),
        ([(0.0, 0.0), (1.0, 1.0), (1.0, 0.0), (0.0, 1.0), (0.0, 0.0)], "self_intersection"),
        ([(0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (0.0, 1.0), (0.0, 0.0)], "self_intersection"),
    ],
)
def test_bad_rings_get_a_code(ring: list[Position], expected: str) -> None:
    assert code(polygon(ring)) == expected


def test_problems_name_the_field_given_and_the_limits() -> None:
    short = problems(polygon([(0.0, 0.0), (1.0, 0.0), (0.0, 0.0)]), field="features.2.geometry")
    many = [
        (math.cos(2 * math.pi * k / MAX_POSITIONS), math.sin(2 * math.pi * k / MAX_POSITIONS))
        for k in range(MAX_POSITIONS)
    ]

    assert short is not None
    assert (short.field, short.params) == ("features.2.geometry", {"min": 4})
    assert code(polygon([*many, many[0]])) == "too_many_points"
    assert not crosses_itself([*many[:-1], many[0]])  # a big ring is checked quickly
