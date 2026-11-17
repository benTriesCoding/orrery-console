"""Checks on service-area polygons (FR-MAP-03), beyond what the schema's shape enforces.

A GeoJSON Polygon is a list of rings (the outline, then any holes); a MultiPolygon is a list
of polygons. Each ring is a closed list of [longitude, latitude] positions. An area is
accepted when
- every ring has at least 4 positions and ends where it starts (ring_too_short {min},
  ring_not_closed);
- every position is a real place: longitude -180..180, latitude -90..90 (position_range);
- no outline crosses itself (self_intersection);
- it has at most MAX_POSITIONS positions in all (too_many_points {max}).

problems() returns the first problem as a FieldError on the field it is given (e.g.
"geometry", or "features.2.geometry" for an import), or None.
"""

from collections.abc import Sequence

from app.schemas.common import GeoMultiPolygon, GeoPolygon, Position
from app.schemas.problem import FieldError

MIN_RING = 4  # three corners and the closing position
MAX_POSITIONS = 5000

Ring = Sequence[Position]


def _orientation(a: Position, b: Position, c: Position) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: Position, b: Position, p: Position) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _segments_cross(a: Position, b: Position, c: Position, d: Position) -> bool:
    """Do segments a-b and c-d touch or cross?"""
    d1, d2 = _orientation(c, d, a), _orientation(c, d, b)
    d3, d4 = _orientation(a, b, c), _orientation(a, b, d)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True
    return (
        (d1 == 0 and _on_segment(c, d, a))
        or (d2 == 0 and _on_segment(c, d, b))
        or (d3 == 0 and _on_segment(a, b, c))
        or (d4 == 0 and _on_segment(a, b, d))
    )


def _adjacent_overlap(ring: Ring, i: int, j: int) -> bool:
    """Neighbouring edges i and j share one corner; do they also run back over each other?"""
    a, b = ring[i], ring[i + 1]
    c, d = ring[j], ring[j + 1]
    shared = b if b in (c, d) else a
    far_a = a if shared == b else b
    far_c = d if shared == c else c
    return (_orientation(a, b, far_c) == 0 and _on_segment(a, b, far_c)) or (
        _orientation(c, d, far_a) == 0 and _on_segment(c, d, far_a)
    )


def crosses_itself(ring: Ring) -> bool:
    """True if two edges of a closed ring meet anywhere except where neighbours join.

    Edges are swept from west to east, so only edges whose longitudes overlap are compared
    (fast enough for thousands of corners).
    """
    edges = len(ring) - 1
    order = sorted(range(edges), key=lambda e: min(ring[e][0], ring[e + 1][0]))
    active: list[int] = []
    for i in order:
        west = min(ring[i][0], ring[i + 1][0])
        active = [j for j in active if max(ring[j][0], ring[j + 1][0]) >= west]
        for j in active:
            low, high = min(i, j), max(i, j)
            if high == low + 1 or (low == 0 and high == edges - 1):
                if _adjacent_overlap(ring, low, high):
                    return True
            elif _segments_cross(ring[low], ring[low + 1], ring[high], ring[high + 1]):
                return True
        active.append(i)
    return False


def _rings(geometry: GeoPolygon | GeoMultiPolygon) -> list[tuple[list[Position], bool]]:
    """Every ring with whether it is an outline (the first ring of a polygon)."""
    polygons = [geometry.coordinates] if isinstance(geometry, GeoPolygon) else geometry.coordinates
    return [(list(ring), index == 0) for rings in polygons for index, ring in enumerate(rings)]


def problems(geometry: GeoPolygon | GeoMultiPolygon, field: str = "geometry") -> FieldError | None:
    """The first problem with an area's geometry, or None if it can be stored."""

    def error(code: str, message: str, **params: str | int | float | bool) -> FieldError:
        return FieldError(field=field, message=message, code=code, params=params or None)

    rings = _rings(geometry)
    if not rings:
        return error("ring_too_short", "Draw at least three corners", min=MIN_RING)
    if sum(len(ring) for ring, _ in rings) > MAX_POSITIONS:
        return error(
            "too_many_points", f"At most {MAX_POSITIONS} points per area", max=MAX_POSITIONS
        )
    for ring, outline in rings:
        if len(ring) < MIN_RING:
            return error("ring_too_short", "Draw at least three corners", min=MIN_RING)
        if ring[0] != ring[-1]:
            return error("ring_not_closed", "A ring must end where it starts")
        if any(not (-180 <= lng <= 180 and -90 <= lat <= 90) for lng, lat in ring):
            return error("position_range", "Longitude -180..180, latitude -90..90")
        if outline and crosses_itself(ring):
            return error("self_intersection", "The outline crosses itself")
    return None
