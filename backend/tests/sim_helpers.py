"""Helpers for the simulator tests: the demo world, loaded straight from seed/daejeon-demo/."""

from functools import cache
from pathlib import Path

from simulator.seed_world import load_seed_world
from simulator.world import World

DEMO_FOLDER = Path(__file__).resolve().parents[2] / "seed" / "daejeon-demo"


@cache
def demo_world() -> World:
    """The Daejeon demo world with its roads and personas (loaded once; World is read-only,
    so sharing it is safe)."""
    return load_seed_world(DEMO_FOLDER)


@cache
def straight_world() -> World:
    """The Daejeon demo world without roads: vehicles drive straight lines (SIM_ROADS=false)."""
    return load_seed_world(DEMO_FOLDER, roads=False)


@cache
def random_world() -> World:
    """The Daejeon demo world without personas: calls at random by the hourly profile."""
    return load_seed_world(DEMO_FOLDER, personas=False)
