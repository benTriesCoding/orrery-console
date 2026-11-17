"""The stress check's own parts (PLAN 13.6, D-196): its start time, its busier seed, its
verdicts. The check itself runs for minutes: `python -m app.stress` (see its docstring)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.providers.mock.seed import region_demand
from app.stress import Plausible, busy_seed, p95, peak_start

SEOUL = ZoneInfo("Asia/Seoul")


def test_the_run_starts_at_seven_on_a_weekday_after_a_weekday() -> None:
    for now, expected in [
        (datetime(2026, 10, 29, 15, 0, tzinfo=SEOUL), datetime(2026, 10, 28, 7, tzinfo=SEOUL)),
        (datetime(2026, 10, 27, 15, 0, tzinfo=SEOUL), datetime(2026, 10, 23, 7, tzinfo=SEOUL)),
        (datetime(2026, 10, 26, 15, 0, tzinfo=SEOUL), datetime(2026, 10, 23, 7, tzinfo=SEOUL)),
        (datetime(2026, 10, 25, 3, 0, tzinfo=SEOUL), datetime(2026, 10, 23, 7, tzinfo=SEOUL)),
    ]:
        start = peak_start(now.astimezone(UTC))
        assert start == expected.astimezone(UTC)
        assert 1 <= start.astimezone(SEOUL).weekday() <= 4  # Tuesday to Friday


def test_the_busy_seed_has_the_vehicles_and_their_drivers(tmp_path: Path) -> None:
    busy_seed(tmp_path, 30)

    folder = tmp_path / "daejeon-demo"
    fleet = json.loads((folder / "vehicles.json").read_text("utf-8"))
    drivers = json.loads((folder / "drivers.json").read_text("utf-8"))
    in_service = [v for v in fleet if not v.get("test_vehicle")]
    assert len(in_service) == 30
    assert len({v["plate_number"] for v in fleet}) == len(fleet)
    assert {d["default_vehicle"] for d in drivers} >= {v["display_name"] for v in in_service}
    assert len({d["phone"] for d in drivers}) == len(drivers)
    assert region_demand(folder) is not None  # the personas still fit its stops


def test_verdicts() -> None:
    assert Plausible("wait", 5.0, 2, 20).ok
    assert not Plausible("wait", 25.0, 2, 20).ok
    assert not Plausible("wait", None, 2, 20).ok
    assert p95([10.0] * 19 + [500.0]) < 500
    assert p95([42.0]) == 42.0
