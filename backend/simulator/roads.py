"""The roads vehicles drive on, and the fastest way between two stops (PLAN 13.1, D-190).

A region's road network comes from its seed folder: `roads.json`, written from
OpenStreetMap by scripts/fetch_roads.py (D-189, format described there), and the optional,
hand-edited `road_speeds.json`:

    {
      "speeds_kmh": {"primary": 40, "residential": 22, ...},   any classes; others default
      "stop_access_kmh": 15
    }

Speeds are typical driving speeds in town for each road class (traffic lights and junctions
included), not speed limits. DEFAULT_SPEEDS_KMH below are used for every class the file
does not name, and when there is no file.

Routers answer "how long, how far and along which points from stop A to stop B":

- StraightRouter: a straight line at a fixed speed. Used when a region has no roads.json,
  or SIM_ROADS=false; it gives exactly the times the simulator used before roads.
- RoadRouter: each stop is attached to the nearest point of a road a minibus may stop on
  (not motorway, trunk or any slip road), and when that road is one-way (one side of a
  divided road) also to the other side; the vehicle drives straight from the stop to that
  point at stop_access_kmh, then along the roads. The fastest path by travel time comes
  from Dijkstra's algorithm, one search per starting stop giving the times to every stop.
  Results are kept for the life of the router, keyed by the stops' positions, so a stop
  moved in the console simply gets new paths. Turn restrictions are not modelled, and a
  vehicle may turn round at a stop on a two-way road.

Everything is deterministic: ties between equally fast paths go to the lower node number,
so the same files give the same paths on every machine (FR-SIM-01).

Run `python -m simulator.roads ../seed/daejeon-demo` from backend/ to check a region's
roads: it prints the network, how far each stop is from its road and how road paths
compare with straight lines.
"""

import heapq
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol

from simulator.geo import EARTH_RADIUS_M, LatLng, distance_m, kmh_to_mps

ROADS_FILE = "roads.json"
SPEEDS_FILE = "road_speeds.json"
FORMAT = 1

DEFAULT_SPEEDS_KMH: Mapping[str, float] = {
    "motorway": 80.0,
    "trunk": 55.0,
    "primary": 40.0,
    "secondary": 35.0,
    "tertiary": 30.0,
    "unclassified": 28.0,
    "residential": 22.0,
    "living_street": 10.0,
    "motorway_link": 45.0,
    "trunk_link": 35.0,
    "primary_link": 35.0,
    "secondary_link": 35.0,
    "tertiary_link": 35.0,
    "service": 15.0,
}
DEFAULT_ACCESS_KMH = 15.0
MIN_SPEED_KMH = 5.0
MAX_SPEED_KMH = 130.0
NO_STOPS = frozenset(
    {"motorway", "trunk", "motorway_link", "trunk_link", "primary_link", "secondary_link"}
    | {"tertiary_link"}
)
OPPOSITE_SIDE_M = 50.0  # how much further the other side of a divided road may be
STRAIGHT_SPEED_KMH = 27.5  # the planning speed before roads (D-063)
FAR_FROM_ROAD_M = 150.0  # a stop further than this from its road is worth a warning

_M_PER_DEG = math.pi * EARTH_RADIUS_M / 180
_CELL_DEG = 0.002  # spatial index cells, about 200 m


class RoadDataError(ValueError):
    """roads.json or road_speeds.json cannot be used; the message names the file."""


# ---------------------------------------------------------------- speeds


@dataclass(frozen=True)
class RoadSpeeds:
    """km/h per road class (every class in DEFAULT_SPEEDS_KMH) and from a stop to its road."""

    by_class: tuple[tuple[str, float], ...] = tuple(DEFAULT_SPEEDS_KMH.items())
    access_kmh: float = DEFAULT_ACCESS_KMH
    source: str = "defaults"  # the file they came from, for messages

    def kmh(self, road_class: str) -> float:
        return dict(self.by_class)[road_class]


def _speed(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise RoadDataError(f"{where}: must be a number of km/h")
    if not MIN_SPEED_KMH <= value <= MAX_SPEED_KMH:
        raise RoadDataError(f"{where}: {value} km/h is outside {MIN_SPEED_KMH:g}-{MAX_SPEED_KMH:g}")
    return float(value)


def speeds_from_data(data: Any, source: str) -> RoadSpeeds:
    if not isinstance(data, dict):
        raise RoadDataError(f"{source}: must be a JSON object")
    unknown = sorted(set(data) - {"speeds_kmh", "stop_access_kmh"})
    if unknown:
        raise RoadDataError(f"{source}: unknown keys {', '.join(unknown)}")
    by_class = dict(DEFAULT_SPEEDS_KMH)
    given = data.get("speeds_kmh", {})
    if not isinstance(given, dict):
        raise RoadDataError(f"{source}: speeds_kmh must be an object of road class: km/h")
    for name, value in given.items():
        if name not in DEFAULT_SPEEDS_KMH:
            known = ", ".join(DEFAULT_SPEEDS_KMH)
            raise RoadDataError(f"{source}: unknown road class {name!r} (known: {known})")
        by_class[name] = _speed(value, f"{source}: speeds_kmh.{name}")
    access = _speed(data.get("stop_access_kmh", DEFAULT_ACCESS_KMH), f"{source}: stop_access_kmh")
    return RoadSpeeds(by_class=tuple(by_class.items()), access_kmh=access, source=source)


def load_speeds(folder: Path) -> RoadSpeeds:
    """The folder's road_speeds.json, or the defaults if it has none."""
    path = folder / SPEEDS_FILE
    if not path.is_file():
        return RoadSpeeds()
    return speeds_from_data(_read_json(path), path.as_posix())


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RoadDataError(f"{path.as_posix()}: cannot be read ({error})") from error


# ---------------------------------------------------------------- the network


def decode_shape(start: LatLng, encoded: str) -> list[LatLng]:
    """An edge's inner points: polyline-encoded differences from its start node (D-189)."""
    points: list[LatLng] = []
    lat, lng = round(start.lat * 1e5), round(start.lng * 1e5)
    index = 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                if index >= len(encoded):
                    raise ValueError("shape ends in the middle of a number")
                byte = ord(encoded[index]) - 63
                if not 0 <= byte < 64:
                    raise ValueError("shape has a character outside the encoding")
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lng += deltas[1]
        points.append(LatLng(lat / 1e5, lng / 1e5))
    return points


@dataclass(frozen=True)
class Edge:
    start: int  # node numbers
    end: int
    road_class: str
    oneway: bool  # True: only from start to end
    length_m: float
    time_s: float
    points: tuple[LatLng, ...]  # start node, inner points, end node
    cumulative_m: tuple[float, ...]  # distance along `points`, scaled to length_m


class _Projection:
    """Local flat coordinates in metres around a reference latitude (fine over ~10 km)."""

    def __init__(self, lat0: float) -> None:
        self.x_scale = _M_PER_DEG * math.cos(math.radians(lat0))

    def xy(self, point: LatLng) -> tuple[float, float]:
        return point.lng * self.x_scale, point.lat * _M_PER_DEG


@dataclass(frozen=True)
class Attachment:
    """Where a stop meets the road: on `edge`, `offset_m` from its start node."""

    edge: int
    offset_m: float
    point: LatLng
    access_m: float  # straight distance from the stop to the point


class RoadNetwork:
    """A region's roads as a directed graph with travel times (read-only once built)."""

    def __init__(
        self,
        nodes: Sequence[LatLng],
        edges: Sequence[Edge],
        speeds: RoadSpeeds,
        source: str = "roads",
    ) -> None:
        self.nodes = tuple(nodes)
        self.edges = tuple(edges)
        self.speeds = speeds
        self.source = source
        # outgoing[n]: (next node, seconds, edge number, forward along the edge?)
        outgoing: list[list[tuple[int, float, int, bool]]] = [[] for _ in self.nodes]
        for number, edge in enumerate(self.edges):
            outgoing[edge.start].append((edge.end, edge.time_s, number, True))
            if not edge.oneway:
                outgoing[edge.end].append((edge.start, edge.time_s, number, False))
        self.outgoing = tuple(tuple(arcs) for arcs in outgoing)
        mean_lat = sum(node.lat for node in self.nodes) / len(self.nodes) if self.nodes else 0.0
        self._projection = _Projection(mean_lat)
        self._cells: dict[tuple[int, int], list[tuple[int, int]]] = {}  # -> (edge, piece)
        for number, edge in enumerate(self.edges):
            if edge.road_class in NO_STOPS:
                continue
            for piece in range(len(edge.points) - 1):
                a, b = edge.points[piece], edge.points[piece + 1]
                for cell in _cells_between(a, b):
                    self._cells.setdefault(cell, []).append((number, piece))

    @property
    def length_m(self) -> float:
        return sum(edge.length_m for edge in self.edges)

    # ------------------------------------------------------------ loading

    @classmethod
    def from_data(cls, data: Any, speeds: RoadSpeeds, source: str = "roads.json") -> "RoadNetwork":
        """Check roads.json (format 1) thoroughly and build the network from it."""
        if not isinstance(data, dict):
            raise RoadDataError(f"{source}: must be a JSON object")
        if data.get("format") != FORMAT:
            raise RoadDataError(
                f"{source}: format {data.get('format')!r} is not {FORMAT}; "
                "write it again with scripts/fetch_roads.py"
            )
        classes = data.get("classes")
        if not isinstance(classes, list) or not all(isinstance(c, str) for c in classes):
            raise RoadDataError(f"{source}: classes must be a list of road class names")
        raw_nodes, raw_edges = data.get("nodes"), data.get("edges")
        if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list) or not raw_edges:
            raise RoadDataError(f"{source}: needs a list of nodes and a non-empty list of edges")
        nodes: list[LatLng] = []
        for number, item in enumerate(raw_nodes):
            if (
                not isinstance(item, list)
                or len(item) != 2
                or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in item)
                or not (-90 <= item[0] <= 90 and -180 <= item[1] <= 180)
            ):
                raise RoadDataError(f"{source}: node {number} must be [lat, lng]")
            nodes.append(LatLng(float(item[0]), float(item[1])))
        edges: list[Edge] = []
        for number, item in enumerate(raw_edges):
            edges.append(_edge(item, number, nodes, classes, speeds, source))
        return cls(nodes, edges, speeds, source)

    # ------------------------------------------------------------ stops

    def attach(self, position: LatLng) -> tuple[Attachment, ...]:
        """Where a stop at `position` meets the roads a minibus may stop on (not motorway,
        trunk or slip roads): the nearest point, and when that is on a one-way road (one
        side of a divided road), also the nearest point of a road going the other way
        within OPPOSITE_SIDE_M more, so the stop serves both sides, as a pair of real stops
        facing each other would."""
        if not self._cells:
            raise RoadDataError(f"{self.source}: no road a stop may be attached to")
        p = self._projection.xy(position)
        row, col = _cell(position)
        found: dict[int, tuple[float, int, float]] = {}  # edge -> (distance, piece, t)
        ring = 0
        while True:
            for cell in _ring(row, col, ring):
                for edge_number, piece in self._cells.get(cell, ()):
                    edge = self.edges[edge_number]
                    a = self._projection.xy(edge.points[piece])
                    b = self._projection.xy(edge.points[piece + 1])
                    distance, t = _to_segment(p, a, b)
                    if edge_number not in found or (distance, piece, t) < found[edge_number]:
                        found[edge_number] = (distance, piece, t)
            # Everything in rings beyond this one is at least ring * cell size away.
            reach = ring * _CELL_DEG * min(_M_PER_DEG, self._projection.x_scale)
            nearest = min((d for d, _, _ in found.values()), default=math.inf)
            if nearest + OPPOSITE_SIDE_M <= reach:
                break
            ring += 1
            if ring > 2000:  # cannot happen with any cells at all; a guard against loops
                raise RoadDataError(f"{self.source}: no road found near {position}")
        ranked = sorted((d, edge, piece, t) for edge, (d, piece, t) in found.items())
        first = ranked[0]
        chosen = [first]
        if self.edges[first[1]].oneway:
            heading = self._heading(first[1], first[2])
            for candidate in ranked[1:]:
                if candidate[0] > first[0] + OPPOSITE_SIDE_M:
                    break
                other = self._heading(candidate[1], candidate[2])
                if heading[0] * other[0] + heading[1] * other[1] < -0.5:  # over 120 degrees
                    chosen.append(candidate)
                    break
        return tuple(self._attachment(d, edge, piece, t) for d, edge, piece, t in chosen)

    def _heading(self, edge_number: int, piece: int) -> tuple[float, float]:
        """The unit direction of travel along one piece of an edge (from start to end)."""
        edge = self.edges[edge_number]
        a = self._projection.xy(edge.points[piece])
        b = self._projection.xy(edge.points[piece + 1])
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        return (0.0, 0.0) if length == 0 else ((b[0] - a[0]) / length, (b[1] - a[1]) / length)

    def _attachment(self, distance: float, edge_number: int, piece: int, t: float) -> Attachment:
        edge = self.edges[edge_number]
        a, b = edge.points[piece], edge.points[piece + 1]
        point = LatLng(a.lat + (b.lat - a.lat) * t, a.lng + (b.lng - a.lng) * t)
        before, after = edge.cumulative_m[piece], edge.cumulative_m[piece + 1]
        return Attachment(
            edge=edge_number,
            offset_m=before + (after - before) * t,
            point=point,
            access_m=distance,
        )


def _edge(
    item: Any,
    number: int,
    nodes: Sequence[LatLng],
    classes: Sequence[str],
    speeds: RoadSpeeds,
    source: str,
) -> Edge:
    where = f"{source}: edge {number}"
    if not isinstance(item, list) or len(item) != 6:
        raise RoadDataError(f"{where} must be [from, to, class, oneway, length_m, shape]")
    start, end, class_index, oneway, length, shape = item
    for value in (start, end, class_index):
        if isinstance(value, bool) or not isinstance(value, int):
            raise RoadDataError(f"{where}: from, to and class must be whole numbers")
    if not (0 <= start < len(nodes) and 0 <= end < len(nodes)) or start == end:
        raise RoadDataError(f"{where}: from and to must be two different nodes")
    if not 0 <= class_index < len(classes) or classes[class_index] not in DEFAULT_SPEEDS_KMH:
        raise RoadDataError(f"{where}: unknown road class")
    if oneway not in (0, 1) or isinstance(oneway, bool):
        raise RoadDataError(f"{where}: oneway must be 0 or 1")
    if isinstance(length, bool) or not isinstance(length, int | float) or length < 1:
        raise RoadDataError(f"{where}: length_m must be at least 1")
    if not isinstance(shape, str):
        raise RoadDataError(f"{where}: shape must be text")
    try:
        inner = decode_shape(nodes[start], shape)
    except ValueError as error:
        raise RoadDataError(f"{where}: {error}") from error
    points = (nodes[start], *inner, nodes[end])
    drawn = [0.0]
    for a, b in pairwise(points):
        drawn.append(drawn[-1] + distance_m(a, b))
    # Lengths were measured on the full shape; the simplified line is a little shorter.
    scale = float(length) / drawn[-1] if drawn[-1] > 0 else 0.0
    road_class = classes[class_index]
    return Edge(
        start=start,
        end=end,
        road_class=road_class,
        oneway=oneway == 1,
        length_m=float(length),
        time_s=float(length) / kmh_to_mps(speeds.kmh(road_class)),
        points=points,
        cumulative_m=tuple(value * scale for value in drawn),
    )


def _cell(point: LatLng) -> tuple[int, int]:
    return math.floor(point.lat / _CELL_DEG), math.floor(point.lng / _CELL_DEG)


def _cells_between(a: LatLng, b: LatLng) -> list[tuple[int, int]]:
    """Every index cell the bounding box of segment a-b touches."""
    (r1, c1), (r2, c2) = _cell(a), _cell(b)
    return [
        (row, col)
        for row in range(min(r1, r2), max(r1, r2) + 1)
        for col in range(min(c1, c2), max(c1, c2) + 1)
    ]


def _ring(row: int, col: int, ring: int) -> list[tuple[int, int]]:
    if ring == 0:
        return [(row, col)]
    cells = []
    for d in range(-ring, ring + 1):
        cells += [(row - ring, col + d), (row + ring, col + d)]
    for d in range(-ring + 1, ring):
        cells += [(row + d, col - ring), (row + d, col + ring)]
    return cells


def _to_segment(
    p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> tuple[float, float]:
    """(distance from p to segment a-b, fraction along it of the nearest point)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2
    t = min(1.0, max(0.0, t))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy), t


# ---------------------------------------------------------------- loading a region


_LOADED: dict[tuple[str, int, int, RoadSpeeds], RoadNetwork] = {}


def load_roads(folder: Path) -> RoadNetwork | None:
    """The folder's road network, or None if it has no roads.json.

    Raises RoadDataError if roads.json or road_speeds.json cannot be used. A network is
    built once per process for the same file and speeds, and shared (it is read-only)."""
    path = folder / ROADS_FILE
    if not path.is_file():
        return None
    speeds = load_speeds(folder)
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, speeds)
    network = _LOADED.get(key)
    if network is None:
        network = RoadNetwork.from_data(_read_json(path), speeds, path.as_posix())
        _LOADED[key] = network
    return network


# ---------------------------------------------------------------- routers


@dataclass(frozen=True)
class RoadLeg:
    """How a vehicle gets from one stop to another."""

    time_s: float
    distance_m: float
    path: tuple[LatLng, ...]  # from the first stop's position to the second's


class Router(Protocol):
    def time_s(self, start: LatLng, end: LatLng) -> float: ...

    def leg(self, start: LatLng, end: LatLng) -> RoadLeg: ...


class StraightRouter:
    """A straight line at a fixed speed: the simulator's behaviour without roads."""

    def __init__(self, speed_kmh: float = STRAIGHT_SPEED_KMH) -> None:
        self._speed_mps = kmh_to_mps(speed_kmh)

    def time_s(self, start: LatLng, end: LatLng) -> float:
        return distance_m(start, end) / self._speed_mps

    def leg(self, start: LatLng, end: LatLng) -> RoadLeg:
        meters = distance_m(start, end)
        return RoadLeg(meters / self._speed_mps, meters, (start, end))


@dataclass
class _Search:
    """One Dijkstra search from a stop: the fastest time to every node, and how."""

    attachments: tuple[Attachment, ...]
    seconds: list[float]
    via: list[tuple[int, bool] | None]  # (edge number, driven forward) that reached the node
    seeded_from: dict[int, int]  # node -> the attachment its search began from


@dataclass(frozen=True)
class _Way:
    """The best way between two stops: from source attachment `source` to target
    attachment `target`, either along one shared edge (node = -1) or through `node`, the
    end of the target's edge where the vehicle comes in."""

    seconds: float
    source: int
    target: int
    node: int


class RoadRouter:
    """Fastest paths on a RoadNetwork between stop positions, computed when first asked."""

    def __init__(self, network: RoadNetwork) -> None:
        self.network = network
        self._access_mps = kmh_to_mps(network.speeds.access_kmh)
        self._attachments: dict[LatLng, tuple[Attachment, ...]] = {}
        self._searches: dict[LatLng, _Search] = {}
        self._legs: dict[tuple[LatLng, LatLng], RoadLeg] = {}
        self._times: dict[tuple[LatLng, LatLng], float] = {}  # dispatch asks very often

    def attachments(self, position: LatLng) -> tuple[Attachment, ...]:
        found = self._attachments.get(position)
        if found is None:
            found = self.network.attach(position)
            self._attachments[position] = found
        return found

    def attachment(self, position: LatLng) -> Attachment:
        """The nearest of the stop's attachments."""
        return self.attachments(position)[0]

    def time_s(self, start: LatLng, end: LatLng) -> float:
        if start == end:
            return 0.0
        key = (start, end)
        found = self._times.get(key)
        if found is None:
            found = self._best(start, end).seconds
            self._times[key] = found
        return found

    def leg(self, start: LatLng, end: LatLng) -> RoadLeg:
        if start == end:
            return RoadLeg(0.0, 0.0, (start, end))
        key = (start, end)
        found = self._legs.get(key)
        if found is None:
            found = self._build_leg(start, end)
            self._legs[key] = found
        return found

    # ------------------------------------------------------------ the search

    def _access_s(self, attachment: Attachment) -> float:
        return attachment.access_m / self._access_mps

    def _along(self, edge: Edge, meters: float) -> float:
        return edge.time_s * max(0.0, meters) / edge.length_m

    def _search(self, start: LatLng) -> _Search:
        found = self._searches.get(start)
        if found is not None:
            return found
        network = self.network
        attachments = self.attachments(start)
        seconds = [math.inf] * len(network.nodes)
        via: list[tuple[int, bool] | None] = [None] * len(network.nodes)
        seeded_from: dict[int, int] = {}
        queue: list[tuple[float, int]] = []

        def begin(node: int, cost: float, attachment: int) -> None:
            if cost < seconds[node]:
                seconds[node] = cost
                seeded_from[node] = attachment
                heapq.heappush(queue, (cost, node))

        for number, attachment in enumerate(attachments):
            edge = network.edges[attachment.edge]
            access = self._access_s(attachment)
            begin(edge.end, access + self._along(edge, edge.length_m - attachment.offset_m), number)
            if not edge.oneway:
                begin(edge.start, access + self._along(edge, attachment.offset_m), number)
        while queue:
            cost, node = heapq.heappop(queue)
            if cost > seconds[node]:
                continue
            for target, step, edge_number, forward in network.outgoing[node]:
                total = cost + step
                if total < seconds[target]:
                    seconds[target] = total
                    via[target] = (edge_number, forward)
                    heapq.heappush(queue, (total, target))
        found = _Search(attachments, seconds, via, seeded_from)
        self._searches[start] = found
        return found

    def _best(self, start: LatLng, end: LatLng) -> _Way:
        search = self._search(start)
        edges = self.network.edges
        options: list[_Way] = []
        for t_number, target in enumerate(self.attachments(end)):
            edge = edges[target.edge]
            arrive = self._access_s(target)
            for s_number, source in enumerate(search.attachments):
                if source.edge != target.edge:
                    continue
                if target.offset_m >= source.offset_m:
                    along = target.offset_m - source.offset_m
                elif not edge.oneway:
                    along = source.offset_m - target.offset_m
                else:
                    continue
                leave = self._access_s(source)
                options.append(
                    _Way(leave + self._along(edge, along) + arrive, s_number, t_number, -1)
                )
            seconds = search.seconds[edge.start] + self._along(edge, target.offset_m) + arrive
            options.append(_Way(seconds, -1, t_number, edge.start))
            if not edge.oneway:
                rest = edge.length_m - target.offset_m
                seconds = search.seconds[edge.end] + self._along(edge, rest) + arrive
                options.append(_Way(seconds, -1, t_number, edge.end))
        best = min(options, key=lambda way: (way.seconds, way.target, way.node, way.source))
        if math.isinf(best.seconds):
            raise RoadDataError(f"{self.network.source}: no road path from {start} to {end}")
        return best

    # ------------------------------------------------------------ the path

    def _build_leg(self, start: LatLng, end: LatLng) -> RoadLeg:
        way = self._best(start, end)
        search = self._search(start)
        edges = self.network.edges
        target = self.attachments(end)[way.target]
        target_edge = edges[target.edge]
        if way.node == -1:
            source = search.attachments[way.source]
            points = [start, source.point, *_part(target_edge, source.offset_m, target.offset_m)]
            meters = source.access_m + abs(target.offset_m - source.offset_m)
        else:
            node = way.node
            steps: list[tuple[int, bool]] = []
            while (step := search.via[node]) is not None:
                steps.append(step)
                edge = edges[step[0]]
                node = edge.start if step[1] else edge.end
            steps.reverse()
            # The walk back ends where the search began: one end of a source attachment's edge.
            source = search.attachments[search.seeded_from[node]]
            first = edges[source.edge]
            leave_to = first.length_m if node == first.end else 0.0
            points = [start, source.point, *_part(first, source.offset_m, leave_to)]
            meters = source.access_m + abs(leave_to - source.offset_m)
            for edge_number, forward in steps:
                edge = edges[edge_number]
                along = edge.points if forward else tuple(reversed(edge.points))
                points += along[1:]
                meters += edge.length_m
            arrive_from = 0.0 if way.node == target_edge.start else target_edge.length_m
            points += _part(target_edge, arrive_from, target.offset_m)
            meters += abs(target.offset_m - arrive_from)
        points += [target.point, end]
        meters += target.access_m
        return RoadLeg(way.seconds, meters, _without_repeats(points))


def _part(edge: Edge, from_m: float, to_m: float) -> list[LatLng]:
    """The points of an edge between two offsets (either direction), ends included."""
    forward = to_m >= from_m
    low, high = (from_m, to_m) if forward else (to_m, from_m)
    inside = [
        point
        for point, offset in zip(edge.points, edge.cumulative_m, strict=True)
        if low < offset < high
    ]
    result = [_at(edge, low), *inside, _at(edge, high)]
    return result if forward else result[::-1]


def _at(edge: Edge, offset_m: float) -> LatLng:
    cumulative = edge.cumulative_m
    offset_m = min(max(offset_m, 0.0), cumulative[-1])
    for piece in range(len(cumulative) - 1):
        if offset_m <= cumulative[piece + 1] or piece == len(cumulative) - 2:
            span = cumulative[piece + 1] - cumulative[piece]
            t = 0.0 if span <= 0 else (offset_m - cumulative[piece]) / span
            a, b = edge.points[piece], edge.points[piece + 1]
            return LatLng(a.lat + (b.lat - a.lat) * t, a.lng + (b.lng - a.lng) * t)
    return edge.points[0]


def _without_repeats(points: Sequence[LatLng]) -> tuple[LatLng, ...]:
    result: list[LatLng] = []
    for point in points:
        if not result or distance_m(result[-1], point) > 0.05:
            result.append(point)
    if len(result) == 1:
        result.append(points[-1])
    return tuple(result)


# ---------------------------------------------------------------- checking a region


def _quantile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def main(argv: Sequence[str] | None = None) -> int:
    """Print how a region's stops connect by road (python -m simulator.roads <folder>)."""
    import argparse
    import time

    from simulator.seed_world import load_seed_world  # here: seed_world uses this module

    parser = argparse.ArgumentParser(
        prog="python -m simulator.roads", description="Check a region's roads.json."
    )
    parser.add_argument("folder", type=Path, help="a region folder, e.g. ../seed/daejeon-demo")
    args = parser.parse_args(argv)
    folder: Path = args.folder
    try:
        started = time.perf_counter()
        network = load_roads(folder)
        loaded_s = time.perf_counter() - started
    except RoadDataError as error:
        print(f"ERROR: {error}")
        return 1
    if network is None:
        print(f"{folder.as_posix()} has no {ROADS_FILE}: vehicles drive in straight lines there")
        return 1

    stops = [stop for stop in load_seed_world(folder).stops if stop.active]
    print(f"Roads of {folder.name} ({network.source})")
    print(
        f"  network      {len(network.nodes):,} nodes, {len(network.edges):,} edges,"
        f" {network.length_m / 1000:,.1f} km, loaded in {loaded_s:.2f} s;"
        f" speeds: {network.speeds.source}"
    )
    router = RoadRouter(network)
    started = time.perf_counter()
    access = {stop.code: router.attachment(stop.position).access_m for stop in stops}
    attach_s = time.perf_counter() - started
    furthest = max(access, key=lambda code: access[code])
    print(
        f"  stops        {len(stops)} active, attached in {attach_s:.2f} s;"
        f" furthest from its road: {furthest} {access[furthest]:.0f} m"
    )
    far = [f"{code} {meters:.0f} m" for code, meters in access.items() if meters > FAR_FROM_ROAD_M]
    if far:
        print(f"  WARNING      more than {FAR_FROM_ROAD_M:.0f} m from a road: {', '.join(far)}")

    straight = StraightRouter()
    ratios: list[tuple[float, str]] = []
    speeds: list[float] = []
    slower: list[float] = []
    started = time.perf_counter()
    try:
        for a in stops:
            for b in stops:
                if a is b:
                    continue
                leg = router.leg(a.position, b.position)
                direct = distance_m(a.position, b.position)
                ratios.append(
                    (leg.distance_m / direct if direct > 0 else 1.0, f"{a.code}->{b.code}")
                )
                speeds.append(leg.distance_m / leg.time_s * 3.6 if leg.time_s > 0 else 0.0)
                before = straight.time_s(a.position, b.position)
                slower.append(leg.time_s / before if before > 0 else 1.0)
    except RoadDataError as error:
        print(f"ERROR: {error}")
        return 1
    paths_s = time.perf_counter() - started
    print(f"  paths        {len(ratios):,} stop pairs, all reachable, in {paths_s:.2f} s")
    if ratios:
        values = [ratio for ratio, _ in ratios]
        largest, pair = max(ratios)
        print(
            f"  road/straight distance  median x{_quantile(values, 0.5):.2f},"
            f" 90 % under x{_quantile(values, 0.9):.2f}, largest x{largest:.2f} ({pair})"
        )
        print(
            f"  speed stop to stop      median {_quantile(speeds, 0.5):.1f} km/h"
            f" (10 % under {_quantile(speeds, 0.1):.1f}, 10 % over {_quantile(speeds, 0.9):.1f})"
        )
        print(
            f"  time vs straight lines at {STRAIGHT_SPEED_KMH:g} km/h"
            f"  median x{_quantile(slower, 0.5):.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
