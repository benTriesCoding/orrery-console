"""Roads in the MockProvider (PLAN 13.1b, D-190): seed check, SIM_ROADS, failing start-up.

Each test works on a copy of the demo seed in its own folder (SEED_DIR), where Daejeon's
folder gets the invented street grid of test_simulator_roads.py as its roads.json.
"""

import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.providers.mock.models import RegionRow
from app.providers.mock.runtime import SimulationRuntime
from app.providers.mock.seed import SeedError, region_folders, roads_for_region, seed_region
from app.providers.mock.world_loader import load_world
from simulator.seed_world import load_seed_world
from tests.test_simulator_roads import _grid_data

REPO_SEED = Path(__file__).resolve().parents[2] / "seed"


@pytest.fixture
def seed_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the demo seed with the invented grid as Daejeon's roads, as SEED_DIR."""
    seed = tmp_path / "seed"
    for folder in region_folders(REPO_SEED):
        shutil.copytree(folder, seed / folder.name)
    for old in seed.glob("*/roads.json"):  # the committed roads, once there are any
        old.unlink()
    (seed / "daejeon-demo" / "roads.json").write_text(json.dumps(_grid_data()), "utf-8")
    monkeypatch.setenv("SEED_DIR", str(seed))
    get_settings.cache_clear()
    return seed


async def _seed_all(seed: Path) -> None:
    for folder in region_folders(seed):
        async with get_sessionmaker()() as session:
            await seed_region(session, folder, get_settings().sim_seed)
            await session.commit()


async def _region(code: str) -> RegionRow:
    async with get_sessionmaker()() as session:
        region = await session.scalar(select(RegionRow).where(RegionRow.code == code))
        assert region is not None
        return region


def test_a_region_is_found_by_its_code(seed_copy: Path) -> None:
    roads = roads_for_region(seed_copy, "DJ")
    assert roads is not None and len(roads.nodes) == 18
    assert roads_for_region(seed_copy, "LV") is None  # no roads.json: straight lines
    assert roads_for_region(seed_copy, "XX") is None  # no such folder
    assert roads_for_region(seed_copy / "missing", "DJ") is None


def test_the_standalone_world_has_roads_unless_asked_not_to(seed_copy: Path) -> None:
    folder = seed_copy / "daejeon-demo"
    assert load_seed_world(folder).roads is not None
    assert load_seed_world(folder, roads=False).roads is None
    assert load_seed_world(seed_copy / "lumen-valley-demo").roads is None


async def test_the_world_gets_the_regions_roads(database_url: str, seed_copy: Path) -> None:
    await _seed_all(seed_copy)
    daejeon, valley = await _region("DJ"), await _region("LV")
    async with get_sessionmaker()() as session:
        world = await load_world(session, daejeon, daejeon.created_at.date())
        other = await load_world(session, valley, valley.created_at.date())
    assert world is not None and world.roads is not None
    assert world.roads.source.endswith("daejeon-demo/roads.json")
    assert other is not None and other.roads is None


async def test_sim_roads_false_keeps_straight_lines(
    database_url: str, seed_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_all(seed_copy)
    monkeypatch.setenv("SIM_ROADS", "false")
    get_settings.cache_clear()
    daejeon = await _region("DJ")
    async with get_sessionmaker()() as session:
        world = await load_world(session, daejeon, daejeon.created_at.date())
    assert world is not None and world.roads is None


async def test_the_seed_refuses_a_broken_roads_file(database_url: str, seed_copy: Path) -> None:
    broken = _grid_data()
    broken["edges"][3][0] = 999
    (seed_copy / "daejeon-demo" / "roads.json").write_text(json.dumps(broken), "utf-8")
    async with get_sessionmaker()() as session:
        with pytest.raises(SeedError, match=r"daejeon-demo/roads\.json: edge 3"):
            await seed_region(session, seed_copy / "daejeon-demo", 42)


async def test_the_seed_refuses_bad_speeds(database_url: str, seed_copy: Path) -> None:
    speeds = seed_copy / "daejeon-demo" / "road_speeds.json"
    speeds.write_text('{"speeds_kmh": {"residential": 500}}', "utf-8")
    async with get_sessionmaker()() as session:
        with pytest.raises(SeedError, match=r"road_speeds\.json: speeds_kmh\.residential"):
            await seed_region(session, seed_copy / "daejeon-demo", 42)


async def test_start_up_fails_on_roads_that_cannot_be_used(
    database_url: str, seed_copy: Path
) -> None:
    await _seed_all(seed_copy)
    (seed_copy / "daejeon-demo" / "roads.json").write_text('{"format": 1}', "utf-8")
    runtime = SimulationRuntime(get_sessionmaker(), seed=42, speed=1.0)
    with pytest.raises(SeedError, match=r"roads\.json"):
        await runtime.load()
