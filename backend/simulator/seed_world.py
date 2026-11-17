"""Build a World straight from a seed folder (seed/<region>/), without the backend.

Used by the standalone runner (python -m simulator) and by the simulator tests, so
both work without a database. In the API, MockProvider builds the World from its
tables instead (with database IDs and the stored schedule).

Here, IDs are the readable seed keys: stop codes ("DJ1"), vehicle display names
("DJ01"), driver keys and operator keys. Passengers are numbered like the database
seed ("DJ000001"). The weekly schedule follows the same staggered pattern as the
database seed: 06:00-22:00 with a lunch and an evening break, vehicles 5+ rest at weekends.
The folder's roads.json and road_speeds.json, if it has them, give the World its roads
(roads.py); roads=False leaves them out (straight lines, like SIM_ROADS=false). Its
demand.json, if it has one, gives the riders' personas (personas.py, D-195); personas=False
leaves them out (calls at random by the hourly profile).
"""

import json
from pathlib import Path
from typing import Any

from simulator.geo import LatLng
from simulator.kinds import BlockKind, StopCallType
from simulator.personas import load_demand_profile
from simulator.roads import load_roads
from simulator.world import SimBlock, SimPassenger, SimRules, SimStop, SimVehicle, World

DEFAULT_PASSENGERS = 300


def _read(folder: Path, name: str) -> Any:
    return json.loads((folder / name).read_text(encoding="utf-8-sig"))


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def standard_week(index: int) -> tuple[SimBlock, ...]:
    """The index-th vehicle's week (same pattern as the database seed's schedule)."""
    blocks: list[SimBlock] = []
    for weekday in range(7):
        if weekday >= 5 and index >= 4:
            continue  # vehicles 5 and 6 rest at weekends
        lunch = 11 * 60 + 30 * index
        evening = 17 * 60 + 20 * index
        afternoon = [(_hhmm(lunch + 60), _hhmm(evening), BlockKind.IN_SERVICE)]
        if index == 5:
            afternoon = [
                (_hhmm(lunch + 60), "15:00", BlockKind.IN_SERVICE),
                ("15:00", "16:30", BlockKind.RESERVED_SERVICE),
                ("16:30", _hhmm(evening), BlockKind.IN_SERVICE),
            ]
        day = [
            ("06:00", "06:30", BlockKind.PREP_WRAPUP),
            ("06:30", _hhmm(lunch), BlockKind.IN_SERVICE),
            (_hhmm(lunch), _hhmm(lunch + 60), BlockKind.BREAK),
            *afternoon,
            (_hhmm(evening), _hhmm(evening + 30), BlockKind.BREAK),
            (_hhmm(evening + 30), "21:30", BlockKind.IN_SERVICE),
            ("21:30", "22:00", BlockKind.PREP_WRAPUP),
        ]
        blocks.extend(SimBlock.from_hhmm(weekday, start, end, kind) for start, end, kind in day)
    return tuple(blocks)


def load_seed_world(
    folder: Path,
    *,
    passengers: int = DEFAULT_PASSENGERS,
    roads: bool = True,
    personas: bool = True,
) -> World:
    region = _read(folder, "region.json")

    stops = tuple(
        SimStop(
            id=feature["properties"]["code"],
            code=feature["properties"]["code"],
            position=LatLng(
                feature["geometry"]["coordinates"][1], feature["geometry"]["coordinates"][0]
            ),
            call_type=StopCallType(feature["properties"]["call_type"]),
            active=feature["properties"]["status"] != "inactive",
        )
        for feature in _read(folder, "stops.geojson")["features"]
    )
    active = [stop for stop in stops if stop.active]

    drivers = {item.get("default_vehicle"): item["key"] for item in _read(folder, "drivers.json")}
    vehicles: list[SimVehicle] = []
    scheduled = 0
    for item in _read(folder, "vehicles.json"):
        if item.get("status", "active") != "active":
            continue  # maintenance / inactive vehicles are not on the road (FR-FLEET-04)
        is_test = bool(item.get("test_vehicle", False))
        name = item["display_name"]
        home = active[(len(vehicles) * 7) % len(active)]  # spread vehicles over the area
        vehicles.append(
            SimVehicle(
                id=name,
                name=name,
                operator_id=item["operator"],
                capacity=int(item["capacity"]),
                home_stop_id=home.id,
                driver_id=drivers.get(name),
                blocks=() if is_test else standard_week(scheduled),
            )
        )
        if not is_test:
            scheduled += 1

    rules = {
        item["operator"]: SimRules(
            max_wait_s=int(item["max_wait_s"]), max_detour_pct=int(item["max_detour_pct"])
        )
        for item in _read(folder, "operating_rules.json")
    }
    code = region["code"]
    riders = tuple(
        SimPassenger(id=f"{code}{n:06d}", public_id=f"{code}{n:06d}")
        for n in range(1, passengers + 1)
    )
    return World(
        region_id=code,
        timezone=region["timezone"],
        stops=stops,
        vehicles=tuple(vehicles),
        passengers=riders,
        rules=rules,
        inquiry_locale=region["default_locale"],
        roads=load_roads(folder) if roads else None,
        demand_profile=(
            load_demand_profile(folder, [stop.code for stop in stops]) if personas else None
        ),
    )
