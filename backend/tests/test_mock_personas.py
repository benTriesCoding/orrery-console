"""Persona demand in the MockProvider (PLAN 13.5, D-195): seed check, each region's own
volume or SIM_CALLS_PER_DAY, SIM_ALL_DAY, failing start-up.

Each test works on a copy of the demo seed in its own folder (SEED_DIR).
"""

import json
import logging
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.providers.mock.models import RegionRow
from app.providers.mock.runtime import SimulationRuntime
from app.providers.mock.seed import SeedError, demand_for_region, region_folders, seed_region
from app.providers.mock.world_loader import load_world

REPO_SEED = Path(__file__).resolve().parents[2] / "seed"


@pytest.fixture
def seed_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the demo seed (without its roads, which these tests do not need)."""
    seed = tmp_path / "seed"
    for folder in region_folders(REPO_SEED):
        shutil.copytree(folder, seed / folder.name, ignore=shutil.ignore_patterns("roads.json"))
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


async def _volume(runtime: SimulationRuntime, region_id: str) -> float:
    async with runtime.engine_for(region_id) as engine:
        assert engine is not None
        return engine.demand.calls_per_day


def test_a_regions_demand_is_found_by_its_code(seed_copy: Path) -> None:
    profile = demand_for_region(seed_copy, "LV")
    assert profile is not None and profile.weekday == 300
    assert demand_for_region(seed_copy, "XX") is None  # no such folder
    (seed_copy / "lumen-valley-demo" / "demand.json").unlink()
    assert demand_for_region(seed_copy, "LV") is None  # no demand.json: calls at random


async def test_the_world_gets_the_regions_personas(database_url: str, seed_copy: Path) -> None:
    await _seed_all(seed_copy)
    daejeon = await _region("DJ")
    async with get_sessionmaker()() as session:
        world = await load_world(session, daejeon, daejeon.created_at.date())
    assert world is not None and world.demand_profile is not None
    assert world.demand_profile.places["transit"] == ("DJ40",)


async def test_sim_all_day_keeps_calls_at_random(
    database_url: str, seed_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_all(seed_copy)
    monkeypatch.setenv("SIM_ALL_DAY", "true")
    get_settings.cache_clear()
    daejeon = await _region("DJ")
    async with get_sessionmaker()() as session:
        world = await load_world(session, daejeon, daejeon.created_at.date())
    assert world is not None and world.demand_profile is None


async def test_the_seed_refuses_a_broken_demand_file(database_url: str, seed_copy: Path) -> None:
    path = seed_copy / "daejeon-demo" / "demand.json"
    data = json.loads(path.read_text("utf-8"))
    data["places"]["work"].append("DJ999")
    path.write_text(json.dumps(data), "utf-8")
    async with get_sessionmaker()() as session:
        with pytest.raises(SeedError, match=r"demand\.json: places\.work: no such stop DJ999"):
            await seed_region(session, seed_copy / "daejeon-demo", 42)


async def test_start_up_fails_on_a_demand_file_that_cannot_be_used(
    database_url: str, seed_copy: Path
) -> None:
    await _seed_all(seed_copy)
    (seed_copy / "daejeon-demo" / "demand.json").write_text('{"personas": {}}', "utf-8")
    runtime = SimulationRuntime(get_sessionmaker(), seed=42, speed=1.0)
    with pytest.raises(SeedError, match=r"demand\.json"):
        await runtime.load()


async def test_each_region_runs_its_own_volume_unless_one_is_set(
    database_url: str, seed_copy: Path, caplog: pytest.LogCaptureFixture
) -> None:
    await _seed_all(seed_copy)
    data = json.loads((seed_copy / "lumen-valley-demo" / "demand.json").read_text("utf-8"))
    data["calls_per_day"]["weekday"] = 420
    (seed_copy / "lumen-valley-demo" / "demand.json").write_text(json.dumps(data), "utf-8")
    daejeon, valley = await _region("DJ"), await _region("LV")

    own = SimulationRuntime(get_sessionmaker(), seed=42, speed=1.0)
    with caplog.at_level(logging.INFO, logger="orrery.simulator"):
        await own.load()
    fixed = SimulationRuntime(get_sessionmaker(), seed=42, speed=1.0, calls_per_day=150)
    await fixed.load()

    assert [await _volume(own, daejeon.id), await _volume(own, valley.id)] == [300, 420]
    assert [await _volume(fixed, daejeon.id), await _volume(fixed, valley.id)] == [150, 150]
    logged = [r for r in caplog.records if r.getMessage() == "simulator_demand"]
    assert {(r.region, r.demand) for r in logged} == {("DJ", "personas"), ("LV", "personas")}  # type: ignore[attr-defined]
