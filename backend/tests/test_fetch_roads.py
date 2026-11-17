"""scripts/fetch_roads.py (PLAN 13.1a, D-189): the road network written to roads.json.

The owner runs the script on his laptop against the Overpass API; here it runs on an
invented Overpass response: a 3 x 3 grid of streets with every case the filter handles.
"""

import importlib.util
import io
import json
import math
import shutil
import sys
import urllib.error
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "fetch_roads.py"
DAEJEON = REPO_ROOT / "seed" / "daejeon-demo"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_roads", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fetch_roads"] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


fr = _load_script()

# ---------------------------------------------------------------- an invented response
#
#   north  7 ---- 8 ---- 9 -> 11 (one-way dead end: dropped)
#          |      v      v
#   17 --- 4 ---- 5 ---- 6        5 -> 10 is a service road (dropped)
#          |      v      ^ (way drawn 9, 6, 3 with oneway=-1: driven 3 -> 6 -> 9)
#   south  1 -50- 2 ---- 3
#           \___13_14_16_/        a primary road in two ways joined at 14 (a plain bend)
#
# 1-4-7 tertiary both ways, 2-5-8 tertiary one-way north, rows residential both ways.
# 17's way starts outside the area (40); 20-21 is an island; 30-31 is private.

LAT0, LNG0, STEP = 36.370, 127.350, 0.001
BOX = fr.Box(south=36.360, west=127.340, north=36.380, east=127.360)


def _grid(row: int, col: int) -> tuple[float, float]:
    return LAT0 + row * STEP, LNG0 + col * STEP


NODES: dict[int, tuple[float, float]] = {
    1: _grid(0, 0), 2: _grid(0, 1), 3: _grid(0, 2),
    4: _grid(1, 0), 5: _grid(1, 1), 6: _grid(1, 2),
    7: _grid(2, 0), 8: _grid(2, 1), 9: _grid(2, 2),
    50: (LAT0, LNG0 + STEP / 2),  # exactly between 1 and 2: simplified away
    10: (LAT0 + 1.5 * STEP, LNG0 + 1.5 * STEP),
    11: (LAT0 + 2.5 * STEP, LNG0 + 2.5 * STEP),
    13: (LAT0 - 0.0006, LNG0 + 0.0005),
    14: (LAT0 - 0.0008, LNG0 + 0.0010),
    16: (LAT0 - 0.0006, LNG0 + 0.0016),
    17: (LAT0 + STEP, LNG0 - STEP),
    40: (36.390, LNG0 - STEP),  # outside the area
    20: (36.362, 127.342), 21: (36.363, 127.343),
    30: (36.365, 127.355), 31: (36.366, 127.356),
}  # fmt: skip


def _way(way_id: int, nodes: list[int], **tags: str) -> dict[str, Any]:
    return {"type": "way", "id": way_id, "nodes": nodes, "tags": tags}


WAYS = [
    _way(100, [1, 50, 2, 3], highway="residential", name="Somewhere-ro"),
    _way(101, [4, 5, 6], highway="residential"),
    _way(102, [7, 8, 9], highway="residential"),
    _way(103, [1, 4, 7], highway="tertiary"),
    _way(104, [2, 5, 8], highway="tertiary", oneway="yes"),
    _way(105, [9, 6, 3], highway="tertiary", oneway="-1"),
    _way(106, [5, 10], highway="service", service="parking_aisle"),
    _way(107, [9, 11], highway="residential", oneway="yes"),
    _way(108, [3, 16, 14], highway="primary"),
    _way(109, [14, 13, 1], highway="primary"),
    _way(110, [40, 17, 4], highway="residential"),
    _way(111, [20, 21], highway="residential"),
    _way(112, [30, 31], highway="residential", access="private"),
]


def _response(ways: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    nodes = [{"type": "node", "id": n, "lat": lat, "lon": lng} for n, (lat, lng) in NODES.items()]
    return {
        "version": 0.6,
        "osm3s": {"timestamp_osm_base": "2026-10-26T00:00:00Z"},
        "elements": [*(WAYS if ways is None else ways), *nodes],
    }


def _roads() -> Any:
    return fr.to_roads(fr.build_network(_response(), BOX))


def _index(roads: Any, osm_node: int) -> int:
    lat, lng = NODES[osm_node]
    return int(roads.nodes.index((round(lat * 1e5), round(lng * 1e5))))


def _edges(roads: Any) -> dict[tuple[int, int], tuple[int, int, int, str]]:
    """(from, to) -> (class, oneway, length, shape), keyed by OSM node IDs."""
    back = {roads.nodes.index(fr_point): n for n, fr_point in _points(roads).items()}
    return {(back[a], back[b]): (c, o, length, shape) for a, b, c, o, length, shape in roads.edges}


def _points(roads: Any) -> dict[int, tuple[int, int]]:
    return {
        n: (round(lat * 1e5), round(lng * 1e5))
        for n, (lat, lng) in NODES.items()
        if (round(lat * 1e5), round(lng * 1e5)) in roads.nodes
    }


# ---------------------------------------------------------------- filtering


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"highway": "residential"}, ("residential", 0)),
        ({"highway": "primary", "oneway": "yes"}, ("primary", 1)),
        ({"highway": "primary", "oneway": "-1"}, ("primary", -1)),
        ({"highway": "motorway"}, ("motorway", 1)),
        ({"highway": "motorway", "oneway": "no"}, ("motorway", 0)),
        ({"highway": "tertiary", "junction": "roundabout"}, ("tertiary", 1)),
        ({"highway": "secondary_link"}, ("secondary_link", 0)),
        ({"highway": "service"}, ("service", 0)),
        ({"highway": "service", "service": "alley"}, ("service", 0)),
        ({"highway": "service", "service": "parking_aisle"}, None),
        ({"highway": "service", "service": "driveway"}, None),
        ({"highway": "service", "service": "drive-through"}, None),
        ({"highway": "track"}, None),
        ({"highway": "footway"}, None),
        ({"highway": "residential", "access": "private"}, None),
        ({"highway": "residential", "motor_vehicle": "no"}, None),
        ({"highway": "residential", "motorcar": "private"}, None),
        ({"highway": "residential", "access": "destination"}, ("residential", 0)),
        ({"highway": "primary", "oneway": "reversible"}, None),
        ({"highway": "pedestrian", "area": "yes"}, None),
    ],
)
def test_which_ways_are_kept(tags: dict[str, str], expected: tuple[str, int] | None) -> None:
    assert fr.keep_way(tags) == expected


def test_the_query_asks_for_the_area_and_every_class() -> None:
    query = fr.overpass_query(BOX)
    assert "(36.36,127.34,36.38,127.36)" in query
    assert "[out:json]" in query
    for name in fr.CLASSES:
        assert name in query


def test_the_area_is_the_regions_areas_and_stops_plus_the_margin() -> None:
    box = fr.region_area(DAEJEON, 1000.0)
    stops = fr.region_stops(DAEJEON)
    assert len(stops) == 39  # one of the 40 demo stops is inactive
    margin_lat = 1000.0 / fr.M_PER_DEG_LAT
    for _, lat, lng in stops:
        assert box.south <= lat - margin_lat and lat + margin_lat <= box.north
        assert box.west < lng < box.east
    width, height = box.size_km()
    assert 6.5 < width < 7.5 and 6.5 < height < 7.5  # the 4.9 x 4.8 km boundary + 2 km
    assert fr.region_area(DAEJEON, 1000.0) == box  # rounded, so always the same box


# ---------------------------------------------------------------- the network


def test_the_network_keeps_the_connected_drivable_roads() -> None:
    roads = _roads()
    assert sorted(_points(roads)) == [1, 2, 3, 4, 5, 6, 7, 8, 9, 17]
    assert len(roads.nodes) == 10  # 50, 13, 14 and 16 are only shape points
    edges = _edges(roads)
    residential, tertiary, primary = (
        fr.CLASSES.index(name) for name in ("residential", "tertiary", "primary")
    )
    both = {(1, 2), (2, 3), (4, 5), (5, 6), (7, 8), (8, 9), (1, 4), (4, 7), (4, 17)}
    one_way = {(2, 5), (5, 8), (3, 6), (6, 9)}
    arc = {(1, 3)}
    keys = {tuple(sorted(key)) if key not in one_way else key for key in edges}
    assert keys == both | one_way | arc
    assert len(roads.edges) == 14
    for key, (road_class, oneway, _, _) in edges.items():
        if key in one_way:
            assert (road_class, oneway) == (tertiary, 1)
        elif tuple(sorted(key)) in arc:
            assert (road_class, oneway) == (primary, 0)
        else:
            assert oneway == 0
            assert road_class == (tertiary if set(key) in ({1, 4}, {4, 7}) else residential)


def test_the_way_drawn_against_its_direction_is_turned_round() -> None:
    edges = _edges(_roads())
    assert (3, 6) in edges and (6, 3) not in edges
    assert (6, 9) in edges and (9, 6) not in edges


def test_a_plain_bend_joins_two_ways_and_keeps_the_shape_and_length() -> None:
    roads = _roads()
    [(key, (_, _, length, shape))] = [
        (key, value) for key, value in _edges(roads).items() if set(key) == {1, 3}
    ]
    start = roads.nodes[_index(roads, key[0])]
    inner = fr.decode_shape(start, shape)
    expected = [13, 14, 16] if key[0] == 1 else [16, 14, 13]
    assert inner == [(round(NODES[n][0] * 1e5), round(NODES[n][1] * 1e5)) for n in expected]
    chain = [1, 13, 14, 16, 3]
    full = sum(fr.haversine_m(NODES[a], NODES[b]) for a, b in pairwise(chain))
    assert length == round(full)


def test_straight_shapes_are_simplified_but_lengths_are_not() -> None:
    edges = _edges(_roads())
    _, _, length, shape = edges[(1, 2)] if (1, 2) in edges else edges[(2, 1)]
    assert shape == ""  # 50 lies on the straight line
    assert length == round(fr.haversine_m(NODES[1], NODES[2]))


def test_ways_are_cut_at_the_edge_of_the_area() -> None:
    edges = _edges(_roads())
    assert (4, 17) in edges or (17, 4) in edges
    for key in edges:
        assert 40 not in key


def test_a_one_way_dead_end_and_an_island_are_dropped() -> None:
    points = _points(_roads())
    for dropped in (10, 11, 20, 21, 30, 31):
        assert dropped not in points


def test_a_closed_way_is_split_so_it_has_two_ends() -> None:
    ring = [
        _way(1, [1, 2, 5, 4, 1], highway="tertiary", junction="roundabout"),
        _way(2, [7, 4], highway="residential"),
    ]
    roads = fr.to_roads(fr.build_network(_response(ring), BOX))
    edges = _edges(roads)
    assert (4, 7) in edges or (7, 4) in edges
    for a, b, *_ in roads.edges:
        assert a != b
    assert all(oneway == 1 for (_, oneway, _, _) in [edges[k] for k in edges if 7 not in k])


def test_the_same_response_gives_the_same_network() -> None:
    first = _roads()
    shuffled = _response()
    shuffled["elements"] = list(reversed(shuffled["elements"]))
    second = fr.to_roads(fr.build_network(shuffled, BOX))
    assert (first.nodes, first.edges) == (second.nodes, second.edges)


# ---------------------------------------------------------------- encoding


def test_shapes_round_trip_from_the_start_node() -> None:
    start = (3637000, 12735000)
    points = [(3637012, 12734990), (3636950, 12735100), (3637000, 12735000)]
    encoded = fr.encode_shape(start, points)
    assert fr.decode_shape(start, encoded) == points
    assert fr.encode_shape(start, []) == ""


def test_simplify_keeps_corners_and_drops_points_on_the_line() -> None:
    straight = [(3637000, 12735000), (3637050, 12735000), (3637100, 12735000)]
    assert fr.simplify(straight) == [0, 2]
    corner = [(3637000, 12735000), (3637050, 12735010), (3637100, 12735000)]  # 9 m off
    assert fr.simplify(corner) == [0, 1, 2]


def test_roads_json_is_valid_json_with_one_item_per_line() -> None:
    roads = _roads()
    text = fr.roads_json(
        roads, BOX, osm_base="2026-10-26T00:00:00Z", written_at="2026-10-26T09:00:00Z"
    )
    data = json.loads(text)
    assert data["format"] == 1
    assert data["attribution"] == "© OpenStreetMap contributors, ODbL 1.0"
    assert data["classes"] == list(fr.CLASSES)
    assert data["bbox"] == [36.36, 127.34, 36.38, 127.36]
    assert len(data["nodes"]) == len(roads.nodes)
    assert [tuple(edge) for edge in data["edges"]] == roads.edges
    assert data["nodes"][0] == [roads.nodes[0][0] / 1e5, roads.nodes[0][1] / 1e5]
    lines = text.splitlines()
    assert len(lines) == 7 + 2 + len(roads.nodes) + 2 + len(roads.edges) + 2
    assert "\r" not in text and text.endswith("]\n}\n")
    for word in ("Somewhere", "name", "highway"):  # no names or tags
        assert word not in text


def test_stop_distances_ignore_motorways() -> None:
    roads = _roads()
    near = ("A", LAT0 + 0.0001, LNG0 + 0.0005)  # about 11 m north of the 1-2 street
    [(code, distance)] = fr.stop_distances(roads, [near])
    assert code == "A" and 10 < distance < 12
    motorway = [
        _way(1, [1, 2], highway="motorway", oneway="no"),
        _way(2, [2, 5, 4, 1], highway="residential"),
    ]
    roads = fr.to_roads(fr.build_network(_response(motorway), BOX))
    [(_, distance)] = fr.stop_distances(roads, [near])
    assert 40 < distance < 50  # the motorway is right there, the residential road is not


# ---------------------------------------------------------------- downloading


class _Answer(io.BytesIO):
    def __enter__(self) -> "_Answer":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def _busy(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "Busy", {}, None)


@contextmanager
def _opener(*answers: object) -> Iterator[tuple[Any, list[Any]]]:
    requests: list[Any] = []
    queue = list(answers)

    def opener(request: Any, timeout: float) -> Any:
        requests.append(request)
        answer = queue.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return _Answer(answer)

    yield opener, requests


def test_a_busy_server_is_asked_once_more() -> None:
    waits: list[float] = []
    with _opener(_busy(429), b'{"elements": []}') as (opener, requests):
        body = fr.fetch_overpass("q", "https://example.invalid", opener=opener, sleep=waits.append)
    assert body == b'{"elements": []}'
    assert waits == [30.0] and len(requests) == 2
    assert requests[0].get_header("User-agent").startswith("orrery-console-demo/")
    assert requests[0].data == b"data=q"


def test_a_second_failure_or_a_bad_request_stops_the_script() -> None:
    with _opener(_busy(504), _busy(504)) as (opener, _), pytest.raises(SystemExit, match="504"):
        fr.fetch_overpass("q", opener=opener, sleep=lambda _: None)
    with _opener(_busy(400)) as (opener, requests), pytest.raises(SystemExit, match="400"):
        fr.fetch_overpass("q", opener=opener, sleep=lambda _: None)
    assert len(requests) == 1
    with (
        _opener(urllib.error.URLError("offline"), urllib.error.URLError("offline")) as (opener, _),
        pytest.raises(SystemExit, match="Could not reach"),
    ):
        fr.fetch_overpass("q", opener=opener, sleep=lambda _: None)


def test_an_incomplete_answer_stops_the_script() -> None:
    raw = json.dumps({"remark": "runtime error: Query timed out", "elements": []}).encode()
    with pytest.raises(SystemExit, match="timed out"):
        fr.parse_response(raw)
    with pytest.raises(SystemExit, match="JSON"):
        fr.parse_response(b"<html>busy</html>")


# ---------------------------------------------------------------- the command


def _region_copy(tmp_path: Path) -> Path:
    folder = tmp_path / "seed" / "daejeon-demo"
    folder.mkdir(parents=True)
    for name in ("region.json", "stops.geojson", "service_areas.geojson"):
        shutil.copy(DAEJEON / name, folder / name)
    return folder


def test_the_command_writes_both_files_from_a_saved_response(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _region_copy(tmp_path)
    saved = tmp_path / "dj.overpass.json"
    saved.write_text(json.dumps(_response()), encoding="utf-8")
    code = fr.main(
        ["daejeon-demo", "--seed-dir", str(tmp_path / "seed"), "--from-file", str(saved)]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Daejeon Demo (daejeon-demo)" in out
    assert "10 nodes, 14 edges" in out
    assert "WARNING" in out  # the invented grid is far from most of the 40 stops
    assert out.rstrip().endswith("Done, with warnings (see above).")

    data = json.loads((folder / "roads.json").read_text(encoding="utf-8"))
    assert data["osm_data_as_of"] == "2026-10-26T00:00:00Z"
    assert len(data["edges"]) == 14
    licence = (folder / "ROADS-LICENSE.md").read_text(encoding="utf-8")
    assert "© OpenStreetMap contributors" in licence
    assert "https://opendatacommons.org/licenses/odbl/1-0/" in licence
    assert "2026-10-26T00:00:00Z" in licence


def test_the_command_downloads_once_per_region(tmp_path: Path) -> None:
    folder = _region_copy(tmp_path)
    queries: list[str] = []

    def fetch(query: str, endpoint: str) -> bytes:
        queries.append(query)
        return json.dumps(_response()).encode()

    clean = fr.run_region(
        folder,
        margin_m=1000.0,
        endpoint=fr.DEFAULT_ENDPOINT,
        from_file=None,
        save_response=tmp_path / "saved.json",
        fetch=fetch,
    )
    assert clean is False  # stops far from the invented grid
    assert len(queries) == 2  # the roads, then the ways near the far stops
    assert "way(around:400," in queries[1] and "out tags geom" in queries[1]
    assert (tmp_path / "saved.json").is_file()
    assert (folder / "roads.json").is_file()


def test_the_command_refuses_a_folder_that_is_not_a_region(tmp_path: Path) -> None:
    (tmp_path / "seed" / "nothing").mkdir(parents=True)
    with pytest.raises(SystemExit):
        fr.main(["nothing", "--seed-dir", str(tmp_path / "seed")])
    with pytest.raises(SystemExit):
        fr.main(["a", "b", "--seed-dir", str(tmp_path / "seed"), "--from-file", "x.json"])


def test_the_committed_road_files_load_if_there_are_any() -> None:
    """Once the owner has fetched a region, its roads.json must be the current format."""
    for path in sorted((REPO_ROOT / "seed").glob("*/roads.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["format"] == fr.FORMAT
        assert set(data["classes"]) <= set(fr.CLASSES)
        nodes = len(data["nodes"])
        for a, b, c, o, length, shape in data["edges"]:
            assert 0 <= a < nodes and 0 <= b < nodes and a != b
            assert 0 <= c < len(data["classes"]) and o in (0, 1) and length >= 1
            assert isinstance(shape, str)
        assert (path.parent / "ROADS-LICENSE.md").is_file()
        assert path.stat().st_size < 2_000_000
        assert math.isfinite(data["bbox"][0])


def test_the_ways_near_a_far_stop_are_described_without_names() -> None:
    def way(tags: dict[str, str], points: list[tuple[float, float]]) -> dict[str, Any]:
        geometry = [{"lat": lat, "lon": lng} for lat, lng in points]
        return {"type": "way", "id": 1, "tags": tags, "geometry": geometry}

    data = {
        "elements": [
            way(
                {"highway": "service", "service": "parking_aisle", "name": "Lot B"},
                [(LAT0 + 0.0001, LNG0), (LAT0 + 0.0001, LNG0 + 0.001)],  # about 11 m
            ),
            way({"highway": "footway"}, [(LAT0 + 0.0003, LNG0), (LAT0 + 0.0003, LNG0 + 0.001)]),
            way({"highway": "residential", "access": "private"}, [(LAT0 + 0.001, LNG0)] * 2),
            way({"highway": "residential"}, [(LAT0 + 0.002, LNG0), (LAT0 + 0.002, LNG0 + 1e-3)]),
        ]
    }
    found = fr.nearest_ways(data, LAT0, LNG0 + 0.0005)
    assert [round(d) for d, _ in found] == [11, 33, 120]
    assert found[0][1] == "highway=service service=parking_aisle (not kept)"
    assert found[1][1] == "highway=footway (not kept)"
    assert found[2][1] == "highway=residential access=private (not kept)"
    assert "Lot B" not in str(found)
    far = fr.nearest_ways(data, LAT0 + 0.002, LNG0 + 0.0005)
    assert far[0][1] == "highway=residential (kept class, not connected)"
    query = fr.nearby_query([("DJ1", 36.37, 127.35)])
    assert "way(around:400,36.370000,127.350000)" in query


def test_the_licence_lists_every_class_in_short_lines() -> None:
    text = fr.licence_text("X", BOX, osm_base=None, written_at="w", endpoint="e")
    assert "service" in text and "tertiary_link" in text
    assert max(len(line) for line in text.splitlines()) <= 92
