"""Geometry helpers for vehicles moving between stops (FR-SIM-05).

Vehicles drive in straight lines between stops (allowed for M1 by FR-SIM-05).
Over a few kilometres, interpolating latitude and longitude linearly is accurate
to well under a metre, so no map projection is needed.

Coordinates are WGS 84; LatLng is (lat, lng) - note GeoJSON uses (lng, lat).
"""

import math
from collections.abc import Iterable
from typing import NamedTuple

EARTH_RADIUS_M = 6_371_008.8  # mean Earth radius


class LatLng(NamedTuple):
    lat: float
    lng: float


def distance_m(a: LatLng, b: LatLng) -> float:
    """Great-circle distance in metres (haversine formula)."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lat = lat2 - lat1
    d_lng = math.radians(b.lng - a.lng)
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def bearing_deg(a: LatLng, b: LatLng) -> float:
    """Compass heading from a to b: 0 = north, 90 = east; always in [0, 360). 0 if a == b."""
    if a == b:
        return 0.0
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lng = math.radians(b.lng - a.lng)
    x = math.sin(d_lng) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lng)
    heading = math.degrees(math.atan2(x, y)) % 360.0
    return 0.0 if heading >= 360.0 else heading  # rounding can give exactly 360.0


def interpolate(a: LatLng, b: LatLng, fraction: float) -> LatLng:
    """The point `fraction` of the way from a to b (fraction is clamped to 0..1)."""
    f = min(1.0, max(0.0, fraction))
    return LatLng(a.lat + (b.lat - a.lat) * f, a.lng + (b.lng - a.lng) * f)


def kmh_to_mps(speed_kmh: float) -> float:
    return speed_kmh / 3.6


# ---------------------------------------------------------------- encoded polylines
# Trip.path is an "encoded polyline" (precision 5): a compact text form of a list of
# points that map libraries understand. Algorithm: round each coordinate to 5 decimals,
# store the difference from the previous point, and write each number in 5-bit chunks.


def _encode_number(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chunks = []
    while value >= 0x20:
        chunks.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chunks.append(chr(value + 63))
    return "".join(chunks)


def encode_polyline(points: Iterable[LatLng], precision: int = 5) -> str:
    factor = 10**precision
    previous_lat = previous_lng = 0
    parts = []
    for point in points:
        lat = round(point.lat * factor)
        lng = round(point.lng * factor)
        parts.append(_encode_number(lat - previous_lat))
        parts.append(_encode_number(lng - previous_lng))
        previous_lat, previous_lng = lat, lng
    return "".join(parts)


def decode_polyline(encoded: str, precision: int = 5) -> list[LatLng]:
    factor = 10**precision
    points: list[LatLng] = []
    index = lat = lng = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lng += deltas[1]
        points.append(LatLng(lat / factor, lng / factor))
    return points
