"""Road network and routers (PLAN 13.1b, D-190): simulator/roads.py.

Most tests use an invented 4 x 4 grid of streets about 220 m apart:

    row 3   12 -- 13 -- 14 -- 15
            |     |     ^     |
    row 2    8 --  9 -- 10 -- 11
            |     |     ^     |       column 2 is one-way northwards
    row 1    4 --  5 --  6 --  7
            |     |     ^     |
    row 0    0 ==  1 ==  2 ==  3      row 0 is a primary road; the rest residential
             \\________________/      a motorway from 0 to 3 south of the grid

The committed roads of the demo regions are checked at the end, once they exist.
"""

import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

from simulator.geo import LatLng, distance_m, kmh_to_mps
from simulator.roads import (
    DEFAULT_SPEEDS_KMH,
    RoadDataError,
    RoadNetwork,
    RoadRouter,
    RoadSpeeds,
    StraightRouter,
    decode_shape,
    load_roads,
    load_speeds,
    speeds_from_data,
)
from simulator.seed_world import load_seed_world

REPO_ROOT = Path(__file__).resolve().parents[2]
LAT0, LNG0, D_LAT, D_LNG = 36.370, 127.350, 0.002, 0.0025
CLASSES = list(DEFAULT_SPEEDS_KMH)
PRIMARY, RESIDENTIAL, MOTORWAY = (CLASSES.index(c) for c in ("primary", "residential", "motorway"))


def _node(row: int, col: int) -> LatLng:
    return LatLng(round(LAT0 + row * D_LAT, 5), round(LNG0 + col * D_LNG, 5))


def _grid_data() -> dict[str, Any]:
    nodes = [_node(row, col) for row in range(4) for col in range(4)]
    nodes.append(LatLng(LAT0 - 0.0015, LNG0))  # 16: motorway end west
    nodes.append(LatLng(LAT0 - 0.0015, LNG0 + 3 * D_LNG))  # 17: motorway end east
    edges: list[list[Any]] = []

    def add(a: int, b: int, road_class: int, oneway: int = 0) -> None:
        length = round(distance_m(nodes[a], nodes[b]))
        edges.append([a, b, road_class, oneway, length, ""])

    for row in range(4):
        for col in range(3):
            add(row * 4 + col, row * 4 + col + 1, PRIMARY if row == 0 else RESIDENTIAL)
    for row in range(3):
        for col in range(4):
            add(row * 4 + col, (row + 1) * 4 + col, RESIDENTIAL, 1 if col == 2 else 0)
    add(0, 16, RESIDENTIAL)
    add(16, 17, MOTORWAY)
    add(17, 3, RESIDENTIAL)
    return {
        "format": 1,
        "classes": CLASSES,
        "nodes": [[n.lat, n.lng] for n in nodes],
        "edges": edges,
    }


def _network(speeds: RoadSpeeds | None = None) -> RoadNetwork:
    return RoadNetwork.from_data(_grid_data(), speeds or RoadSpeeds(), "grid")


def _between(a: LatLng, b: LatLng, fraction: float, north_m: float = 0.0) -> LatLng:
    """A point `fraction` of the way from a to b, moved north_m metres north."""
    return LatLng(
        a.lat + (b.lat - a.lat) * fraction + north_m / 111_195, a.lng + (b.lng - a.lng) * fraction
    )


def _seconds(meters: float, kmh: float) -> float:
    return meters / kmh_to_mps(kmh)


# ---------------------------------------------------------------- speeds


def test_speeds_default_and_can_be_changed_per_class() -> None:
    assert RoadSpeeds().kmh("residential") == 22.0
    speeds = speeds_from_data({"speeds_kmh": {"residential": 30}, "stop_access_kmh": 12}, "f")
    assert speeds.kmh("residential") == 30.0
    assert speeds.kmh("primary") == DEFAULT_SPEEDS_KMH["primary"]  # not named: default
    assert speeds.access_kmh == 12.0
    assert set(dict(speeds.by_class)) == set(DEFAULT_SPEEDS_KMH)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "must be a JSON object"),
        ({"speed": {}}, "unknown keys speed"),
        ({"speeds_kmh": {"footway": 5}}, "unknown road class 'footway'"),
        ({"speeds_kmh": {"primary": 300}}, "outside 5-130"),
        ({"speeds_kmh": {"primary": "fast"}}, "must be a number"),
        ({"speeds_kmh": {"primary": True}}, "must be a number"),
        ({"stop_access_kmh": 0}, "outside 5-130"),
        ({"speeds_kmh": [40]}, "speeds_kmh must be an object"),
    ],
)
def test_bad_speeds_are_refused_with_the_file_name(data: Any, message: str) -> None:
    with pytest.raises(RoadDataError, match=r"road_speeds\.json") as error:
        speeds_from_data(data, "seed/x/road_speeds.json")
    assert message in str(error.value)


def test_speeds_come_from_the_folder_or_the_defaults(tmp_path: Path) -> None:
    assert load_speeds(tmp_path) == RoadSpeeds()
    (tmp_path / "road_speeds.json").write_text('{"speeds_kmh": {"primary": 50}}', "utf-8")
    assert load_speeds(tmp_path).kmh("primary") == 50.0


def test_the_committed_speed_files_are_the_defaults() -> None:
    for path in sorted((REPO_ROOT / "seed").glob("*/road_speeds.json")):
        speeds = load_speeds(path.parent)
        assert dict(speeds.by_class) == DEFAULT_SPEEDS_KMH, path
        assert speeds.access_kmh == 15.0


# ---------------------------------------------------------------- the network


def test_the_network_has_travel_times_by_class() -> None:
    network = _network()
    assert len(network.nodes) == 18 and len(network.edges) == 27
    primary = network.edges[0]
    assert primary.road_class == "primary"
    assert primary.time_s == pytest.approx(_seconds(primary.length_m, 40.0))
    one_way = next(e for e in network.edges if e.start == 2 and e.end == 6)
    assert one_way.oneway and one_way.time_s == pytest.approx(_seconds(one_way.length_m, 22.0))
    assert [arc[0] for arc in network.outgoing[6]].count(2) == 0  # no way back down column 2


def test_faster_speeds_give_shorter_times() -> None:
    fast = _network(speeds_from_data({"speeds_kmh": {"residential": 44}}, "f"))
    assert fast.edges[3].time_s == pytest.approx(_network().edges[3].time_s / 2)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(format=2), "format 2 is not 1"),
        (lambda d: d.update(edges=[]), "non-empty list of edges"),
        (lambda d: d["nodes"].append([95.0, 0.0]), "node 18 must be [lat, lng]"),
        (lambda d: d["edges"].append([0, 99, 0, 0, 10, ""]), "edge 27: from and to"),
        (lambda d: d["edges"].append([0, 0, 0, 0, 10, ""]), "edge 27: from and to"),
        (lambda d: d["edges"].append([0, 1, 99, 0, 10, ""]), "edge 27: unknown road class"),
        (lambda d: d["edges"].append([0, 1, 0, 2, 10, ""]), "edge 27: oneway must be 0 or 1"),
        (lambda d: d["edges"].append([0, 1, 0, 0, 0, ""]), "edge 27: length_m must be at least 1"),
        (lambda d: d["edges"].append([0, 1, 0, 0, 10, "_"]), "edge 27: shape ends"),
        (lambda d: d["edges"].append([0, 1, 0, 0, 10]), "edge 27 must be [from, to"),
        (lambda d: d.update(classes=["primary", 3]), "classes must be a list"),
    ],
)
def test_a_bad_roads_file_is_refused_with_its_name(change: Any, message: str) -> None:
    data = _grid_data()
    change(data)
    with pytest.raises(RoadDataError, match=r"seed/x/roads\.json") as error:
        RoadNetwork.from_data(data, RoadSpeeds(), "seed/x/roads.json")
    assert message in str(error.value)


def test_shapes_decode_like_the_script_writes_them() -> None:
    spec = importlib.util.spec_from_file_location(
        "fetch_roads_for_shapes", REPO_ROOT / "scripts" / "fetch_roads.py"
    )
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    sys.modules["fetch_roads_for_shapes"] = script
    spec.loader.exec_module(script)
    start = (3637000, 12735000)
    inner = [(3637012, 12734990), (3636950, 12735100)]
    encoded = script.encode_shape(start, inner)
    decoded = decode_shape(LatLng(36.37, 127.35), encoded)
    assert [(round(p.lat * 1e5), round(p.lng * 1e5)) for p in decoded] == inner


def test_a_curved_edge_is_drawn_along_its_shape_but_keeps_its_length() -> None:
    data = _grid_data()
    # Edge 0 (node 0 to 1) bends 50 m south on the way; its length says 300 m.
    middle = (round((LAT0 - 0.00045) * 1e5), round((LNG0 + D_LNG / 2) * 1e5))
    start = (round(LAT0 * 1e5), round(LNG0 * 1e5))
    data["edges"][0][4] = 300
    data["edges"][0][5] = "".join(_encode(v) for v in (middle[0] - start[0], middle[1] - start[1]))
    edge = RoadNetwork.from_data(data, RoadSpeeds()).edges[0]
    assert len(edge.points) == 3 and edge.points[1].lat < LAT0
    assert edge.cumulative_m[-1] == pytest.approx(300.0)


def _encode(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    out = ""
    while value >= 0x20:
        out += chr((0x20 | (value & 0x1F)) + 63)
        value >>= 5
    return out + chr(value + 63)


# ---------------------------------------------------------------- stops on roads


def test_a_stop_attaches_to_the_nearest_road_it_may_use() -> None:
    network = _network()
    stop = _between(_node(1, 0), _node(1, 1), 0.25, north_m=20)  # 20 m north of 4-5
    [attached] = network.attach(stop)
    edge = network.edges[attached.edge]
    assert {edge.start, edge.end} == {4, 5}
    assert attached.access_m == pytest.approx(20, abs=0.5)
    assert attached.offset_m == pytest.approx(edge.length_m * 0.25, abs=1)


def test_a_stop_never_attaches_to_a_motorway() -> None:
    network = _network()
    on_motorway = _between(network.nodes[16], network.nodes[17], 0.5)
    [attached] = network.attach(on_motorway)
    assert network.edges[attached.edge].road_class != "motorway"
    assert attached.access_m > 100  # the primary road, about 167 m north


def test_a_stop_far_from_every_road_still_attaches() -> None:
    network = _network()
    far = LatLng(LAT0 + 0.05, LNG0 + 0.05)  # about 6 km away
    [attached] = network.attach(far)
    assert network.edges[attached.edge].start in (14, 15, 11)
    assert attached.access_m > 5000


# ---------------------------------------------------------------- routers


def test_the_straight_router_is_the_old_planning_speed() -> None:
    router = StraightRouter()
    a, b = _node(0, 0), _node(3, 3)
    assert router.time_s(a, b) == pytest.approx(distance_m(a, b) / (27.5 / 3.6))
    leg = router.leg(a, b)
    assert leg.path == (a, b) and leg.distance_m == pytest.approx(distance_m(a, b))


def test_along_one_street_the_time_is_the_road_plus_the_way_to_it() -> None:
    network = _network()
    router = RoadRouter(network)
    a = _between(_node(1, 0), _node(1, 1), 0.2, north_m=10)
    b = _between(_node(1, 0), _node(1, 1), 0.8, north_m=10)
    edge = network.edges[network.attach(a)[0].edge]
    expected = _seconds(edge.length_m * 0.6, 22.0) + _seconds(20, 15.0)
    assert router.time_s(a, b) == pytest.approx(expected, rel=0.01)
    assert router.time_s(b, a) == pytest.approx(expected, rel=0.01)  # two-way street


def test_one_way_streets_are_driven_only_their_way() -> None:
    router = RoadRouter(_network())
    south = _between(_node(0, 2), _node(1, 2), 0.5)  # on the one-way column, 6 -> 2 is not allowed
    north = _between(_node(2, 2), _node(3, 2), 0.5)
    up, down = router.leg(south, north), router.leg(north, south)
    assert up.distance_m == pytest.approx(2 * 222, abs=2)  # straight up the column
    # Down: on to node 14, across, down column 1 or 3, across and up to the stop.
    assert down.distance_m == pytest.approx(111 + 224 + 3 * 222 + 224 + 111, abs=5)
    assert down.time_s > 2.5 * up.time_s


def test_the_fastest_path_prefers_the_faster_road() -> None:
    router = RoadRouter(_network())
    a = _between(_node(1, 0), _node(1, 1), 0.1, north_m=5)
    b = _between(_node(1, 2), _node(1, 3), 0.9, north_m=5)
    leg = router.leg(a, b)
    # Down to the primary road (40 km/h) and back up is longer but not faster here:
    # row 1 at 22 km/h is 600 m; the detour is 600 m + 2 x 222 m. Straight along row 1.
    assert max(p.lat for p in leg.path) - min(p.lat for p in leg.path) < 0.0001
    fast = RoadRouter(_network(speeds_from_data({"speeds_kmh": {"primary": 120}}, "f")))
    detour = fast.leg(a, b)
    assert min(p.lat for p in detour.path) == pytest.approx(LAT0, abs=1e-6)  # via row 0
    assert detour.time_s < leg.time_s and detour.distance_m > leg.distance_m


def test_a_leg_runs_from_stop_to_stop_and_matches_its_time() -> None:
    router = RoadRouter(_network())
    a = _between(_node(0, 0), _node(0, 1), 0.5, north_m=15)
    b = _between(_node(3, 2), _node(3, 3), 0.5, north_m=-15)
    leg = router.leg(a, b)
    assert leg.path[0] == a and leg.path[-1] == b
    assert leg.time_s == router.time_s(a, b)
    drawn = sum(distance_m(p, q) for p, q in zip(leg.path, leg.path[1:], strict=False))
    assert drawn == pytest.approx(leg.distance_m, rel=0.01)
    assert leg.distance_m > distance_m(a, b)
    assert router.leg(a, b) is leg  # kept
    assert router.leg(a, a).time_s == 0.0


def test_the_same_files_give_the_same_paths() -> None:
    first, second = RoadRouter(_network()), RoadRouter(_network())
    points = [_between(_node(r, 0), _node(r, 3), f) for r in range(4) for f in (0.1, 0.5, 0.9)]
    for a in points:
        for b in points:
            assert first.leg(a, b) == second.leg(a, b)


def test_every_stop_reaches_every_other_one_on_the_grid() -> None:
    router = RoadRouter(_network())
    points = [_between(_node(r, c), _node(r, c + 1), 0.5) for r in range(4) for c in range(3)]
    for a in points:
        for b in points:
            if a != b:
                assert math.isfinite(router.time_s(a, b))


# ---------------------------------------------------------------- loading a region


def test_a_folder_without_roads_has_none(tmp_path: Path) -> None:
    assert load_roads(tmp_path) is None


def test_a_region_loads_once_and_is_shared(tmp_path: Path) -> None:
    (tmp_path / "roads.json").write_text(json.dumps(_grid_data()), encoding="utf-8")
    first = load_roads(tmp_path)
    assert first is not None and first is load_roads(tmp_path)
    (tmp_path / "road_speeds.json").write_text('{"speeds_kmh": {"primary": 50}}', "utf-8")
    changed = load_roads(tmp_path)
    assert changed is not first and changed is not None
    assert changed.speeds.kmh("primary") == 50.0


def test_a_broken_roads_file_names_itself(tmp_path: Path) -> None:
    (tmp_path / "roads.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RoadDataError, match=r"roads\.json: cannot be read"):
        load_roads(tmp_path)


# ---------------------------------------------------------------- the demo regions


ROAD_FOLDERS = sorted(path.parent for path in (REPO_ROOT / "seed").glob("*/roads.json"))


@pytest.mark.parametrize("folder", ROAD_FOLDERS, ids=[f.name for f in ROAD_FOLDERS])
def test_every_demo_stop_reaches_every_other_one_by_road(folder: Path) -> None:
    network = load_roads(folder)
    assert network is not None
    assert (folder / "ROADS-LICENSE.md").is_file()
    router = RoadRouter(network)
    stops = [stop for stop in load_seed_world(folder).stops if stop.active]
    assert len(stops) >= 2
    for stop in stops:
        assert router.attachment(stop.position).access_m < 300, stop.code
    for a in stops:
        for b in stops:
            if a is b:
                continue
            leg = router.leg(a.position, b.position)
            straight = distance_m(a.position, b.position)
            assert leg.distance_m >= straight * 0.99, (a.code, b.code)
            # Campus and cul-de-sac areas give real detours of up to about 9 times (D-190);
            # far more would mean a broken network.
            assert leg.distance_m < straight * 12 + 1000, (a.code, b.code)
            assert 5 < leg.distance_m / leg.time_s * 3.6 < 80, (a.code, b.code)  # km/h


# ---------------------------------------------------------------- divided roads


def _divided_road(slip: bool = False) -> RoadNetwork:
    """A divided primary road running east-west, 1 km long, carriageways 30 m apart and
    joined at both ends; with slip=True, a slip road beside the northern carriageway."""
    north, south = LAT0 + 0.00027, LAT0  # about 30 m apart
    west, east = LNG0, LNG0 + 0.0112  # about 1 km
    nodes = [[north, west], [north, east], [south, east], [south, west]]
    edges: list[list[Any]] = [
        [0, 1, PRIMARY, 1, 1000, ""],  # north side, eastbound
        [1, 2, RESIDENTIAL, 0, 30, ""],
        [2, 3, PRIMARY, 1, 1000, ""],  # south side, westbound
        [3, 0, RESIDENTIAL, 0, 30, ""],
    ]
    if slip:
        nodes += [[north + 0.0001, west + 0.002], [north + 0.0001, west + 0.004]]
        edges.append([4, 5, CLASSES.index("primary_link"), 0, 178, ""])
        edges += [[0, 4, RESIDENTIAL, 0, 180, ""], [5, 1, RESIDENTIAL, 0, 640, ""]]
    data = {"format": 1, "classes": CLASSES, "nodes": nodes, "edges": edges}
    return RoadNetwork.from_data(data, RoadSpeeds(), "divided")


def test_a_stop_by_a_divided_road_serves_both_sides() -> None:
    network = _divided_road()
    stop = LatLng(LAT0 + 0.00036, LNG0 + 0.005)  # 10 m north of the eastbound side
    near, far = network.attach(stop)
    assert network.edges[near.edge].start == 0 and near.access_m == pytest.approx(10, abs=1)
    assert network.edges[far.edge].start == 2 and far.access_m == pytest.approx(40, abs=1)
    router = RoadRouter(network)
    west = LatLng(LAT0 + 0.00036, LNG0 + 0.002)  # 10 m north, 270 m further west
    leg = router.leg(stop, west)
    # Westwards on the westbound side (crossing to it), not round the whole block.
    assert leg.distance_m < 400
    assert leg.path[0] == stop and leg.path[-1] == west
    assert router.time_s(west, stop) < _seconds(400, 40.0) + _seconds(100, 15.0)


def test_a_stop_by_a_two_way_road_has_one_attachment() -> None:
    [attached] = _network().attach(_between(_node(1, 0), _node(1, 1), 0.5, north_m=20))
    assert attached.access_m == pytest.approx(20, abs=0.5)


def test_a_stop_is_never_on_a_slip_road() -> None:
    network = _divided_road(slip=True)
    beside_the_slip = LatLng(LAT0 + 0.00037 + 0.0001, LNG0 + 0.003)  # 1 m from the slip road
    for attached in network.attach(beside_the_slip):
        assert network.edges[attached.edge].road_class != "primary_link"


def test_service_roads_are_slow() -> None:
    assert RoadSpeeds().kmh("service") == 15.0
