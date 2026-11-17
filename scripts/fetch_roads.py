"""Download the drivable roads around a demo region from OpenStreetMap (PLAN 13.1, D-189).

Cloud sessions cannot reach OpenStreetMap, so the owner runs this on his laptop, once per
region, and commits what it writes next to the region's other seed files:

    seed/<region>/roads.json          the road network the simulator drives on
    seed/<region>/ROADS-LICENSE.md    where the data comes from and its licence (ODbL 1.0)

Standard library only, so any Python 3.12 runs it. Run it from the repository root:

    py -3.12 scripts/fetch_roads.py daejeon-demo lumen-valley-demo
    py -3.12 scripts/fetch_roads.py daejeon-demo --margin-m 500
    py -3.12 scripts/fetch_roads.py daejeon-demo --save-response dj.overpass.json
    py -3.12 scripts/fetch_roads.py daejeon-demo --from-file dj.overpass.json

The area is the bounding box of the region's service areas and stops plus a margin
(1 km by default), so a path between two stops can leave the service area a little, as a
driver would. One request per region goes to the Overpass API; if the server is busy the
script waits 30 s and tries once more (--endpoint names another Overpass server).

What is kept: roads a car may use, of the classes in CLASSES: plain service roads (as on a
campus or in a hospital's grounds) but not parking aisles, driveways or drive-throughs; no
tracks or paths; nothing marked access=no or private. Ways are cut at the edge of the
area. Only the largest strongly connected part is kept, so every point on it can be reached
from every other one. Chains of ways through plain bends are joined into one edge, and
shapes are simplified to within 2 m; lengths are measured on the original shapes.

roads.json (format 1) keeps only what the simulator needs, one node or edge per line:
  nodes   [lat, lng] of every junction and dead end, 5 decimals (about 1 m)
  edges   [from, to, class, oneway, length_m, shape]
          from, to  indexes into "nodes"
          class     index into "classes"
          oneway    1 = may only be driven from `from` to `to`; 0 = both ways
          length_m  length along the original shape in whole metres (at least 1)
          shape     the points between `from` and `to` (not the ends), each written as
                    its difference from the point before, starting at the `from` node,
                    in the number encoding of encoded polylines (precision 5); "" when
                    the edge is a straight line
No names, OpenStreetMap IDs or other tags are kept.

When a stop is more than 150 m from every road it may be attached to, the script asks the
Overpass API once more for the ways around those stops and prints the nearest ones with
the tags that decide whether they are kept (highway, service, access, ...; never names), so
it is clear why the stop is far from the roads (--no-nearby skips this).
"""

import argparse
import json
import math
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

FORMAT = 1
DEFAULT_ENDPOINT = "https://overpass-api.de/api/interpreter"
USER_AGENT = "orrery-console-demo/1.0 (scripts/fetch_roads.py; one request per demo region)"
DEFAULT_MARGIN_M = 1000.0
SIMPLIFY_M = 2.0
RETRY_WAIT_S = 30.0
TIMEOUT_S = 180
WARN_SIZE_BYTES = 1_000_000
WARN_STOP_DISTANCE_M = 150.0
ATTRIBUTION = "© OpenStreetMap contributors, ODbL 1.0"

# Road classes (OpenStreetMap highway=*) in the order roads.json numbers them. Stops are
# never attached to the classes in NO_STOPS (a minibus does not stop on a motorway or on a
# slip road).
CLASSES = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "living_street",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
    "service",
)
NO_STOPS = frozenset(
    {"motorway", "trunk", "motorway_link", "trunk_link", "primary_link", "secondary_link"}
    | {"tertiary_link"}
)
# highway=service is kept only without a service=* kind, or as an alley.
SERVICE_KINDS = frozenset({"", "alley"})
NEARBY_RADIUS_M = 400
# The tags printed for the ways near a far stop (never names).
NEARBY_TAGS = ("highway", "service", "access", "vehicle", "motor_vehicle", "motorcar", "area")
_CLOSED = frozenset({"no", "private"})
_ACCESS_KEYS = ("access", "vehicle", "motor_vehicle", "motorcar")

EARTH_RADIUS_M = 6_371_008.8
M_PER_DEG_LAT = math.pi * EARTH_RADIUS_M / 180


# ---------------------------------------------------------------- the area


@dataclass(frozen=True)
class Box:
    south: float
    west: float
    north: float
    east: float

    def contains(self, lat: float, lng: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lng <= self.east

    def size_km(self) -> tuple[float, float]:
        """(east-west, north-south) size in km."""
        mid = math.radians((self.south + self.north) / 2)
        width = (self.east - self.west) * M_PER_DEG_LAT * math.cos(mid) / 1000
        return width, (self.north - self.south) * M_PER_DEG_LAT / 1000

    def as_list(self) -> list[float]:
        return [self.south, self.west, self.north, self.east]


def _positions(geometry: Any) -> Iterable[tuple[float, float]]:
    """Every [lng, lat] pair in a GeoJSON geometry's coordinates, as (lat, lng)."""
    stack = [geometry["coordinates"]]
    while stack:
        item = stack.pop()
        if len(item) >= 2 and all(isinstance(value, int | float) for value in item[:2]):
            yield float(item[1]), float(item[0])
        else:
            stack.extend(item)


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise SystemExit(f"Missing file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def region_area(folder: Path, margin_m: float) -> Box:
    """The bounding box of the region's service areas and stops, plus margin_m on each
    side, rounded outwards to 4 decimals (about 10 m) so the same files give the same box."""
    points: list[tuple[float, float]] = []
    for name in ("service_areas.geojson", "stops.geojson"):
        for feature in _read_json(folder / name)["features"]:
            points.extend(_positions(feature["geometry"]))
    if not points:
        raise SystemExit(f"{folder}: no service areas or stops to take the area from")
    south = min(lat for lat, _ in points)
    north = max(lat for lat, _ in points)
    west = min(lng for _, lng in points)
    east = max(lng for _, lng in points)
    d_lat = margin_m / M_PER_DEG_LAT
    d_lng = margin_m / (M_PER_DEG_LAT * math.cos(math.radians((south + north) / 2)))
    return Box(
        south=math.floor((south - d_lat) * 1e4) / 1e4,
        west=math.floor((west - d_lng) * 1e4) / 1e4,
        north=math.ceil((north + d_lat) * 1e4) / 1e4,
        east=math.ceil((east + d_lng) * 1e4) / 1e4,
    )


def region_stops(folder: Path) -> list[tuple[str, float, float]]:
    """(code, lat, lng) of the region's active stops."""
    stops = []
    for feature in _read_json(folder / "stops.geojson")["features"]:
        properties = feature["properties"]
        if properties.get("status") == "inactive":
            continue
        lng, lat = feature["geometry"]["coordinates"][:2]
        stops.append((str(properties["code"]), float(lat), float(lng)))
    return stops


# ---------------------------------------------------------------- downloading


def overpass_query(box: Box) -> str:
    """Drivable ways in the box with their nodes. The script filters again (keep_way), so
    a saved response gives the same result; the filter here only makes the download smaller."""
    classes = "|".join(CLASSES)
    closed = "".join(f'["{key}"!~"^(no|private)$"]' for key in _ACCESS_KEYS)
    bbox = f"{box.south},{box.west},{box.north},{box.east}"
    return (
        f"[out:json][timeout:{TIMEOUT_S - 30}];\n"
        f'way["highway"~"^({classes})$"]["area"!="yes"]{closed}({bbox});\n'
        "out body;\n"
        ">;\n"
        "out skel qt;\n"
    )


Opener = Callable[..., Any]


def fetch_overpass(
    query: str,
    endpoint: str = DEFAULT_ENDPOINT,
    *,
    opener: Opener = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep,
    retry_wait_s: float = RETRY_WAIT_S,
) -> bytes:
    """POST the query; on a busy server (429, 502-504) or a network error, wait and try once
    more. Any other HTTP error stops the script."""
    data = urllib.parse.urlencode({"data": query}).encode()
    for attempt in (1, 2):
        request = urllib.request.Request(endpoint, data=data, method="POST")
        request.add_header("User-Agent", USER_AGENT)
        request.add_header("Accept", "application/json")
        try:
            with opener(request, timeout=TIMEOUT_S) as response:
                body: bytes = response.read()
                return body
        except urllib.error.HTTPError as error:
            if error.code not in (429, 502, 503, 504) or attempt == 2:
                raise SystemExit(f"Overpass API answered {error.code} {error.reason}") from error
            reason = f"busy ({error.code})"
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 2:
                raise SystemExit(f"Could not reach {endpoint}: {error}") from error
            reason = f"not reachable ({error})"
        print(f"  the Overpass API is {reason}; trying again in {retry_wait_s:.0f} s")
        sleep(retry_wait_s)
    raise AssertionError("unreachable")


def parse_response(raw: bytes) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as error:
        raise SystemExit(f"The Overpass API did not return JSON: {raw[:200]!r}") from error
    remark = str(data.get("remark", ""))
    if "error" in remark.lower():  # e.g. a timeout: the elements would be incomplete
        raise SystemExit(f"The Overpass API reported a problem: {remark}")
    return data


# ---------------------------------------------------------------- building the network


def keep_way(tags: dict[str, str]) -> tuple[str, int] | None:
    """(class, direction) of a way a car may use, or None. Direction: 0 both ways,
    1 only along the way's node order, -1 only against it."""
    highway = tags.get("highway", "")
    if highway not in CLASSES or tags.get("area") == "yes":
        return None
    if highway == "service" and tags.get("service", "") not in SERVICE_KINDS:
        return None  # parking aisles, driveways, drive-throughs, emergency access
    if any(tags.get(key) in _CLOSED for key in _ACCESS_KEYS):
        return None
    oneway = tags.get("oneway", "")
    if oneway in ("yes", "true", "1"):
        return highway, 1
    if oneway in ("-1", "reverse"):
        return highway, -1
    if oneway in ("no", "false", "0"):
        return highway, 0
    if oneway in ("reversible", "alternating"):
        return None  # the direction changes during the day
    if tags.get("junction") in ("roundabout", "circular") or highway == "motorway":
        return highway, 1  # one-way by convention
    return highway, 0


@dataclass
class Segment:
    """A stretch of road between two network nodes, with every OSM node along it."""

    nodes: list[int]  # OSM node IDs, first and last are network nodes
    road_class: str
    oneway: bool  # True: only from nodes[0] to nodes[-1]


@dataclass
class Network:
    coords: dict[int, tuple[float, float]]  # OSM node ID -> (lat, lng)
    segments: list[Segment]
    ways_read: int = 0
    ways_kept: int = 0
    length_in_area_m: float = 0.0  # every kept way inside the area, before connectivity
    notes: list[str] = field(default_factory=list)


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    d_lat = lat2 - lat1
    d_lng = math.radians(b[1] - a[1])
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def path_length_m(coords: dict[int, tuple[float, float]], nodes: Sequence[int]) -> float:
    return sum(haversine_m(coords[a], coords[b]) for a, b in pairwise(nodes))


def _pieces_inside(
    nodes: list[int], coords: dict[int, tuple[float, float]], box: Box
) -> list[list[int]]:
    """The runs of consecutive nodes that lie inside the box (a way is cut at its edge)."""
    pieces: list[list[int]] = []
    current: list[int] = []
    for node in nodes:
        position = coords.get(node)
        if position is not None and box.contains(*position):
            if not current or current[-1] != node:  # skip a repeated node
                current.append(node)
        else:
            if len(current) >= 2:
                pieces.append(current)
            current = []
    if len(current) >= 2:
        pieces.append(current)
    return pieces


def build_network(data: dict[str, Any], box: Box) -> Network:
    """Ways -> segments between junctions, with only the largest strongly connected part."""
    coords: dict[int, tuple[float, float]] = {}
    ways: list[dict[str, Any]] = []
    for element in data.get("elements", []):
        if element.get("type") == "node":
            coords[int(element["id"])] = (float(element["lat"]), float(element["lon"]))
        elif element.get("type") == "way":
            ways.append(element)
    network = Network(coords=coords, segments=[], ways_read=len(ways))

    # 1. Kept ways, cut to the area, all pointing in their direction of travel.
    pieces: list[tuple[list[int], str, bool]] = []
    for way in sorted(ways, key=lambda item: int(item["id"])):
        kept = keep_way({str(k): str(v) for k, v in way.get("tags", {}).items()})
        if kept is None:
            continue
        road_class, direction = kept
        nodes = [int(node) for node in way.get("nodes", [])]
        if direction == -1:
            nodes.reverse()
        way_pieces = _pieces_inside(nodes, coords, box)
        if way_pieces:
            network.ways_kept += 1
        for piece in way_pieces:
            network.length_in_area_m += path_length_m(coords, piece)
            pieces.append((piece, road_class, direction != 0))

    # 2. Network nodes: the ends of every piece, and nodes used more than once.
    uses: dict[int, int] = {}
    for piece, _, _ in pieces:
        for node in piece:
            uses[node] = uses.get(node, 0) + 1
        uses[piece[0]] += 1
        uses[piece[-1]] += 1
    junctions = {node for node, count in uses.items() if count >= 2}

    # 3. Split the pieces at network nodes; a loop is split once more in its middle.
    segments: list[Segment] = []
    for piece, road_class, oneway in pieces:
        start = 0
        for index in range(1, len(piece)):
            if piece[index] in junctions:
                segments.extend(_split_loop(piece[start : index + 1], road_class, oneway))
                start = index
    network.segments = _largest_component(segments)
    network.segments = _join_plain_bends(network.segments)
    return network


def _split_loop(nodes: list[int], road_class: str, oneway: bool) -> list[Segment]:
    if nodes[0] != nodes[-1]:
        return [Segment(nodes, road_class, oneway)]
    if len(nodes) < 3:
        return []  # a node joined to itself
    middle = len(nodes) // 2
    return [
        Segment(nodes[: middle + 1], road_class, oneway),
        Segment(nodes[middle:], road_class, oneway),
    ]


def _largest_component(segments: list[Segment]) -> list[Segment]:
    """The segments whose both ends are in the largest strongly connected component."""
    arcs: dict[int, list[int]] = {}
    back: dict[int, list[int]] = {}
    for segment in segments:
        a, b = segment.nodes[0], segment.nodes[-1]
        arcs.setdefault(a, []).append(b)
        back.setdefault(b, []).append(a)
        arcs.setdefault(b, [])
        back.setdefault(a, [])
        if not segment.oneway:
            arcs[b].append(a)
            back[a].append(b)

    # Kosaraju's algorithm, iterative: finish order on the graph, then the reversed graph.
    order: list[int] = []
    seen: set[int] = set()
    for root in sorted(arcs):
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(arcs[root]))]
        while stack:
            node, successors = stack[-1]
            for successor in successors:
                if successor not in seen:
                    seen.add(successor)
                    stack.append((successor, iter(arcs[successor])))
                    break
            else:
                stack.pop()
                order.append(node)
    component: dict[int, int] = {}
    sizes: list[int] = []
    for root in reversed(order):
        if root in component:
            continue
        number = len(sizes)
        component[root] = number
        size = 0
        todo = [root]
        while todo:
            node = todo.pop()
            size += 1
            for predecessor in back[node]:
                if predecessor not in component:
                    component[predecessor] = number
                    todo.append(predecessor)
        sizes.append(size)
    if not sizes:
        return []
    largest = max(range(len(sizes)), key=lambda number: (sizes[number], -number))
    return [
        segment
        for segment in segments
        if component[segment.nodes[0]] == largest and component[segment.nodes[-1]] == largest
    ]


def _join_plain_bends(segments: list[Segment]) -> list[Segment]:
    """Join two segments that meet at a node used by nothing else, when they are the same
    class and can be driven through in the same way (where one OSM way simply continues)."""
    alive: dict[int, Segment] = dict(enumerate(segments))
    touching: dict[int, set[int]] = {}
    for key, segment in alive.items():
        touching.setdefault(segment.nodes[0], set()).add(key)
        touching.setdefault(segment.nodes[-1], set()).add(key)
    next_key = len(segments)
    for node in sorted(touching):
        keys = touching[node]
        if len(keys) != 2:
            continue
        first, second = (alive[key] for key in sorted(keys))
        if first.road_class != second.road_class or first.oneway != second.oneway:
            continue
        if first.oneway:
            if first.nodes[-1] == node and second.nodes[0] == node:
                before, after = first, second
            elif second.nodes[-1] == node and first.nodes[0] == node:
                before, after = second, first
            else:
                continue  # both leave or both enter here
            joined_nodes = before.nodes + after.nodes[1:]
        else:
            head = first.nodes if first.nodes[-1] == node else first.nodes[::-1]
            tail = second.nodes if second.nodes[0] == node else second.nodes[::-1]
            joined_nodes = head + tail[1:]
        if joined_nodes[0] == joined_nodes[-1]:
            continue  # would become a loop
        for key in sorted(keys):
            old = alive.pop(key)
            touching[old.nodes[0]].discard(key)
            touching[old.nodes[-1]].discard(key)
        joined = Segment(joined_nodes, first.road_class, first.oneway)
        alive[next_key] = joined
        touching[joined.nodes[0]].add(next_key)
        touching[joined.nodes[-1]].add(next_key)
        next_key += 1
    return list(alive.values())


# ---------------------------------------------------------------- writing roads.json


def _e5(value: float) -> int:
    return round(value * 1e5)


def _encode_number(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chunks = []
    while value >= 0x20:
        chunks.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chunks.append(chr(value + 63))
    return "".join(chunks)


def encode_shape(start: tuple[int, int], points: Sequence[tuple[int, int]]) -> str:
    """Points (lat, lng in 1e-5 degrees) as differences from the point before, from start."""
    parts = []
    previous_lat, previous_lng = start
    for lat, lng in points:
        parts.append(_encode_number(lat - previous_lat))
        parts.append(_encode_number(lng - previous_lng))
        previous_lat, previous_lng = lat, lng
    return "".join(parts)


def decode_shape(start: tuple[int, int], encoded: str) -> list[tuple[int, int]]:
    """The reverse of encode_shape (the simulator has its own copy)."""
    points: list[tuple[int, int]] = []
    lat, lng = start
    index = 0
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
        points.append((lat, lng))
    return points


def simplify(points: list[tuple[int, int]], tolerance_m: float = SIMPLIFY_M) -> list[int]:
    """Indexes of the points to keep so the line stays within tolerance_m of the original
    (Douglas-Peucker); the first and last are always kept."""
    if len(points) <= 2:
        return list(range(len(points)))
    lat0 = math.radians(points[0][0] / 1e5)
    x_scale = M_PER_DEG_LAT * math.cos(lat0) / 1e5
    y_scale = M_PER_DEG_LAT / 1e5
    xy = [(lng * x_scale, lat * y_scale) for lat, lng in points]
    keep = {0, len(points) - 1}
    todo = [(0, len(points) - 1)]
    while todo:
        first, last = todo.pop()
        worst, worst_index = 0.0, -1
        for index in range(first + 1, last):
            distance = _segment_distance(xy[index], xy[first], xy[last])
            if distance > worst:
                worst, worst_index = distance, index
        if worst > tolerance_m:
            keep.add(worst_index)
            todo.append((first, worst_index))
            todo.append((worst_index, last))
    return sorted(keep)


def _segment_distance(
    p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = (
        0.0
        if length2 == 0
        else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    )
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


@dataclass(frozen=True)
class Roads:
    """roads.json in memory: what is written, and what the summary reports."""

    nodes: list[tuple[int, int]]  # 1e-5 degrees
    edges: list[tuple[int, int, int, int, int, str]]
    lengths_m: dict[str, float]  # by class, both directions counted once


def to_roads(network: Network) -> Roads:
    coords = network.coords
    ends = sorted(
        {node for s in network.segments for node in (s.nodes[0], s.nodes[-1])},
        key=lambda node: (_e5(coords[node][0]), _e5(coords[node][1]), node),
    )
    index = {node: number for number, node in enumerate(ends)}
    nodes = [(_e5(coords[node][0]), _e5(coords[node][1])) for node in ends]
    edges: set[tuple[int, int, int, int, int, str]] = set()
    lengths: dict[str, float] = {}
    for segment in network.segments:
        points = [(_e5(coords[node][0]), _e5(coords[node][1])) for node in segment.nodes]
        kept = simplify(points)
        inner = [points[i] for i in kept[1:-1]]
        start = nodes[index[segment.nodes[0]]]
        length = path_length_m(coords, segment.nodes)
        lengths[segment.road_class] = lengths.get(segment.road_class, 0.0) + length
        edges.add(
            (
                index[segment.nodes[0]],
                index[segment.nodes[-1]],
                CLASSES.index(segment.road_class),
                1 if segment.oneway else 0,
                max(1, round(length)),
                encode_shape(start, inner),
            )
        )
    return Roads(nodes=nodes, edges=sorted(edges), lengths_m=lengths)


def roads_json(roads: Roads, box: Box, *, osm_base: str | None, written_at: str) -> str:
    """The file's text: a small JSON header, then one node or edge per line."""

    def number(value: int) -> str:
        return f"{value / 1e5:.5f}"

    header = {
        "format": FORMAT,
        "attribution": ATTRIBUTION,
        "source": "OpenStreetMap through the Overpass API, by scripts/fetch_roads.py",
        "osm_data_as_of": osm_base,
        "written_at": written_at,
        "bbox": box.as_list(),
        "classes": list(CLASSES),
    }
    lines = ["{"]
    for key, value in header.items():
        lines.append(f"  {json.dumps(key)}: {json.dumps(value, ensure_ascii=False)},")
    lines.append('  "nodes": [')
    node_lines = [f"    [{number(lat)}, {number(lng)}]" for lat, lng in roads.nodes]
    lines.append(",\n".join(node_lines))
    lines.append("  ],")
    lines.append('  "edges": [')
    edge_lines = [
        f"    [{a}, {b}, {c}, {o}, {length}, {json.dumps(shape)}]"
        for a, b, c, o, length, shape in roads.edges
    ]
    lines.append(",\n".join(edge_lines))
    lines.append("  ]")
    lines.append("}")
    return "\n".join(line for line in lines if line) + "\n"


def licence_text(
    region_name: str, box: Box, *, osm_base: str | None, written_at: str, endpoint: str
) -> str:
    south, west, north, east = (f"{value:.4f}" for value in box.as_list())
    data_date = osm_base or "unknown"
    kept = textwrap.fill(
        f"Kept: ways with `highway` = {', '.join(CLASSES)} (service roads only without a"
        " `service` kind or as an alley), except areas, ways closed to cars (`access`,"
        " `vehicle`, `motor_vehicle` or `motorcar` = no or private) and ways whose direction"
        " changes during the day.",
        width=90,
        initial_indent="- ",
        subsequent_indent="  ",
        break_on_hyphens=False,
    )
    return f"""# Road data licence ({region_name})

`roads.json` in this folder is made from OpenStreetMap data.

**© OpenStreetMap contributors.** OpenStreetMap data is available under the Open Database
License (ODbL) 1.0: <https://opendatacommons.org/licenses/odbl/1-0/>. See
<https://www.openstreetmap.org/copyright>.

`roads.json` is a derivative database of OpenStreetMap, so it is also available under the
ODbL 1.0. Maps that draw these roads show "© OpenStreetMap contributors" (in this console
through `MAP_ATTRIBUTION`, which the map tiles need too).

## How it was made

- Written on {written_at} by `scripts/fetch_roads.py` from the Overpass API
  ({endpoint}); OpenStreetMap data as of {data_date}.
- Area: south {south}, west {west}, north {north}, east {east} (the region's service
  areas and stops plus a margin).
{kept}
- Changed: names, IDs and every other tag removed; ways cut at the edge of the area; only
  the largest strongly connected part kept; ways joined where one simply continues
  another; shapes simplified to within {SIMPLIFY_M:g} m; lengths measured on the original
  shapes.
"""


# ---------------------------------------------------------------- checking the stops


def stop_distances(roads: Roads, stops: list[tuple[str, float, float]]) -> list[tuple[str, float]]:
    """(code, metres to the nearest road a stop may attach to) for every stop."""
    allowed = {CLASSES.index(name) for name in CLASSES if name not in NO_STOPS}
    if not stops:
        return []
    lat0 = math.radians(sum(lat for _, lat, _ in stops) / len(stops))
    x_scale = M_PER_DEG_LAT * math.cos(lat0) / 1e5
    y_scale = M_PER_DEG_LAT / 1e5
    lines: list[list[tuple[float, float]]] = []
    for a, b, road_class, _, _, shape in roads.edges:
        if road_class not in allowed:
            continue
        points = [roads.nodes[a], *decode_shape(roads.nodes[a], shape), roads.nodes[b]]
        lines.append([(lng * x_scale, lat * y_scale) for lat, lng in points])
    result = []
    for code, lat, lng in stops:
        p = (_e5(lng) * x_scale, _e5(lat) * y_scale)
        best = math.inf
        for line in lines:
            for start, end in pairwise(line):
                # quick rejection: both ends further away than the best so far on one axis
                if (start[0] - p[0] > best and end[0] - p[0] > best) or (
                    p[0] - start[0] > best and p[0] - end[0] > best
                ):
                    continue
                best = min(best, _segment_distance(p, start, end))
        result.append((code, best))
    return result


def nearby_query(stops: Sequence[tuple[str, float, float]], radius_m: int = NEARBY_RADIUS_M) -> str:
    """Every way with a highway tag within radius_m of the stops, with tags and shape."""
    around = "".join(
        f'  way(around:{radius_m},{lat:.6f},{lng:.6f})["highway"];\n' for _, lat, lng in stops
    )
    return f"[out:json][timeout:60];\n(\n{around});\nout tags geom;\n"


def describe_way(tags: dict[str, str]) -> str:
    """The tags that decide whether a way is kept, and what the script made of them."""
    shown = " ".join(f"{key}={tags[key]}" for key in NEARBY_TAGS if key in tags)
    return f"{shown} ({'kept class, not connected' if keep_way(tags) else 'not kept'})"


def nearest_ways(
    data: dict[str, Any], lat: float, lng: float, limit: int = 3
) -> list[tuple[float, str]]:
    """The nearest ways of a nearby_query answer: (metres, description), one per kind."""
    x_scale = M_PER_DEG_LAT * math.cos(math.radians(lat))
    p = (lng * x_scale, lat * M_PER_DEG_LAT)
    best: dict[str, float] = {}
    for element in data.get("elements", []):
        points = element.get("geometry") or []
        if element.get("type") != "way" or not points:
            continue
        line = [(float(q["lon"]) * x_scale, float(q["lat"]) * M_PER_DEG_LAT) for q in points]
        pieces = list(pairwise(line)) or [(line[0], line[0])]
        distance = min(_segment_distance(p, a, b) for a, b in pieces)
        description = describe_way({str(k): str(v) for k, v in element.get("tags", {}).items()})
        best[description] = min(distance, best.get(description, math.inf))
    return sorted((distance, text) for text, distance in best.items())[:limit]


# ---------------------------------------------------------------- the command


def _kb(size: int) -> str:
    return f"{size / 1000:,.0f} KB"


def _print_nearby(
    stops: list[tuple[str, float, float]], endpoint: str, fetch: Callable[[str, str], bytes]
) -> None:
    try:
        data = parse_response(fetch(nearby_query(stops), endpoint))
    except SystemExit as error:
        print(f"  (could not ask for the ways near those stops: {error})")
        return
    for code, lat, lng in stops:
        found = nearest_ways(data, lat, lng)
        listed = "; ".join(f"{d:.0f} m {text}" for d, text in found) or "no ways within 400 m"
        print(f"  near {code:<9} {listed}")


def run_region(
    folder: Path,
    *,
    margin_m: float,
    endpoint: str,
    from_file: Path | None,
    save_response: Path | None,
    now: datetime | None = None,
    fetch: Callable[[str, str], bytes] = fetch_overpass,
    nearby: bool = True,
) -> bool:
    """Fetch, build and write one region. Returns False if there were warnings."""
    region = _read_json(folder / "region.json")
    region_name = str(region.get("name", {}).get("en") or folder.name)
    box = region_area(folder, margin_m)
    width, height = box.size_km()
    print(f"{region_name} ({folder.name})")
    print(
        f"  area           {box.south:.4f},{box.west:.4f} to {box.north:.4f},{box.east:.4f}"
        f" ({width:.1f} x {height:.1f} km, margin {margin_m:.0f} m)"
    )

    started = time.monotonic()
    if from_file is not None:
        raw = from_file.read_bytes()
        source = f"read {from_file}"
    else:
        raw = fetch(overpass_query(box), endpoint)
        source = f"downloaded in {time.monotonic() - started:.0f} s"
        if save_response is not None:
            save_response.write_bytes(raw)
    data = parse_response(raw)
    network = build_network(data, box)
    ways = network.ways_read
    osm_nodes = sum(1 for e in data.get("elements", []) if e.get("type") == "node")
    print(f"  response       {ways:,} ways, {osm_nodes:,} nodes ({_kb(len(raw))}), {source}")
    if not network.segments:
        raise SystemExit(f"{folder.name}: no drivable roads in the area")

    roads = to_roads(network)
    total_m = sum(roads.lengths_m.values())
    share = 100 * total_m / network.length_in_area_m if network.length_in_area_m else 0.0
    print(
        f"  kept           {len(roads.nodes):,} nodes, {len(roads.edges):,} edges,"
        f" {total_m / 1000:,.1f} km of road ({share:.1f} % of the road in the area)"
    )
    by_class = ", ".join(
        f"{name} {roads.lengths_m[name] / 1000:.1f}" for name in CLASSES if name in roads.lengths_m
    )
    print(f"  km by class    {by_class}")

    warnings = False
    distances = stop_distances(roads, region_stops(folder))
    if distances:
        code, furthest = max(distances, key=lambda item: item[1])
        print(
            f"  stops          {len(distances)} active;"
            f" furthest from a road: {code} {furthest:.0f} m"
        )
        far = [f"{c} {d:.0f} m" for c, d in distances if d > WARN_STOP_DISTANCE_M]
        if far:
            warnings = True
            far_codes = {c for c, d in distances if d > WARN_STOP_DISTANCE_M}
            print(
                f"  WARNING        more than {WARN_STOP_DISTANCE_M:.0f} m from a road:"
                f" {', '.join(far)}"
            )
            far_stops = [stop for stop in region_stops(folder) if stop[0] in far_codes]
            if nearby and from_file is None:
                _print_nearby(far_stops, endpoint, fetch)

    moment = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    osm_base = data.get("osm3s", {}).get("timestamp_osm_base")
    text = roads_json(roads, box, osm_base=osm_base, written_at=moment)
    roads_path = folder / "roads.json"
    roads_path.write_text(text, encoding="utf-8", newline="\n")
    licence_path = folder / "ROADS-LICENSE.md"
    licence_path.write_text(
        licence_text(region_name, box, osm_base=osm_base, written_at=moment, endpoint=endpoint),
        encoding="utf-8",
        newline="\n",
    )
    size = roads_path.stat().st_size
    print(f"  wrote          {roads_path.as_posix()} ({_kb(size)}), {licence_path.as_posix()}")
    if size > WARN_SIZE_BYTES:
        warnings = True
        print("  WARNING        roads.json is over 1 MB; try a smaller --margin-m")
    return not warnings


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write seed/<region>/roads.json and ROADS-LICENSE.md from OpenStreetMap."
    )
    parser.add_argument("regions", nargs="+", help="region folder names, e.g. daejeon-demo")
    parser.add_argument("--seed-dir", type=Path, default=Path("seed"), help="default: seed")
    parser.add_argument("--margin-m", type=float, default=DEFAULT_MARGIN_M)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="Overpass API URL")
    parser.add_argument(
        "--from-file", type=Path, help="use a saved Overpass response instead of downloading"
    )
    parser.add_argument(
        "--save-response", type=Path, help="also save the downloaded response (one region)"
    )
    parser.add_argument(
        "--no-nearby",
        action="store_true",
        help="do not ask which ways lie near stops that are far from the roads",
    )
    args = parser.parse_args(argv)
    if (args.from_file or args.save_response) and len(args.regions) != 1:
        parser.error("--from-file and --save-response take exactly one region")
    if not args.seed_dir.is_dir():
        parser.error(f"seed folder not found: {args.seed_dir} (run from the repository root)")

    clean = True
    for number, name in enumerate(args.regions):
        if number:
            print()
        folder = args.seed_dir / name
        if not (folder / "region.json").is_file():
            parser.error(f"not a region folder (no region.json): {folder}")
        clean &= run_region(
            folder,
            margin_m=args.margin_m,
            endpoint=args.endpoint,
            from_file=args.from_file,
            save_response=args.save_response,
            nearby=not args.no_nearby,
        )
    print()
    print("Done." if clean else "Done, with warnings (see above).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
