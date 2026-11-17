"""Determinism and the standalone runner (Phase 4.6, FR-SIM-01).

"Deterministic for a given SIM_SEED": the same seed and start give exactly the same
calls, trips and events, however often the simulation is advanced (every second, or
in one jump) and whether or not anyone looks at the vehicles in between.
"""

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from simulator.__main__ import main
from simulator.engine import Engine
from simulator.records import ListSink
from tests.sim_helpers import DEMO_FOLDER, demo_world

START = datetime(2026, 10, 5, 0, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
DAY = timedelta(days=1)


def simulate(seed: int, step: timedelta | None = None, *, look: bool = False) -> ListSink:
    """One demo day; advanced in `step`s (or in one jump), optionally reading states."""
    sink = ListSink()
    engine = Engine(demo_world(), seed=seed, start=START, sink=sink)
    if step is None:
        engine.advance_to(START + DAY)
        return sink
    moment = START
    while moment < START + DAY:
        moment = min(moment + step, START + DAY)
        engine.advance_to(moment)
        if look:
            engine.vehicle_states()
            engine.active_calls()
    return sink


def same(first: ListSink, second: ListSink) -> bool:
    return (
        first.call_updates == second.call_updates
        and first.trips == second.trips
        and first.events == second.events
    )


def test_the_same_seed_gives_identical_results() -> None:
    first = simulate(42)

    assert first.events  # the day was not empty
    assert same(first, simulate(42))


def test_results_do_not_depend_on_how_often_the_simulation_advances() -> None:
    one_jump = simulate(42)

    assert same(one_jump, simulate(42, timedelta(seconds=10), look=True))
    assert same(one_jump, simulate(42, timedelta(minutes=7)))


def test_another_seed_gives_another_day() -> None:
    assert not same(simulate(42), simulate(43))


def test_a_later_start_gives_new_ids() -> None:
    sink = ListSink()
    Engine(demo_world(), seed=42, start=START + timedelta(hours=1), sink=sink).advance_to(
        START + DAY
    )

    assert not {call.id for call in sink.calls.values()} & set(simulate(42).calls)


# ---------------------------------------------------------------- standalone runner


def test_runner_prints_a_reproducible_summary(capsys: pytest.CaptureFixture[str]) -> None:
    arguments = ["--seed", "42", "--start", "2026-10-05", "--events", "3"]

    assert main(arguments) == 0
    first = capsys.readouterr().out
    assert main(arguments) == 0
    second = capsys.readouterr().out

    assert first == second
    assert first.startswith("Region DJ, seed 42: 1 day(s) from 2026-10-05 00:00 (Asia/Seoul)")
    assert "calls: " in first and "completed" in first and "distance driven" in first
    assert "first 3 events:" in first
    events = first.split("first 3 events:\n")[1].splitlines()
    assert len(events) == 3 and all(re.match(r"  \d\d:\d\d:\d\d  [a-z_]+", e) for e in events)
    assert "vehicle_status_changed   DJ01  from=offline to=idle" in first or (
        "call_created" in first  # personas book the first trips ahead (D-195)
    )


def test_runner_accepts_another_seed_folder_and_rejects_bad_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--seed-dir", str(DEMO_FOLDER), "--start", "2026-10-05", "--days", "0.5"]) == 0
    assert "0.5 day(s)" in capsys.readouterr().out

    for bad in (["--speed", "100"], ["--days", "0"], ["--start", "yesterday"]):
        with pytest.raises(SystemExit):
            main(bad)
