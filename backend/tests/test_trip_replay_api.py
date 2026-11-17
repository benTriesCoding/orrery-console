"""Trip replay over HTTP (Phase 6.4, requirements 7.2, FR-OPS-05..08).

The same two simulated hours as test_trips_api.py (Monday 2026-10-05 from 09:00 Seoul time).
Covered: the window in the region's own time, what the replay carries, the default length,
and the parameter checks. Permissions are in test_access_matrix.py, provider behaviour in
tests/contract/.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.models import TripRow, VehicleRow
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from tests.factories import api_login

REPLAY = f"{API_V1_PREFIX}/trips/replay"
# The timeline's event types, in the order they happen at a stop.
TIMELINE = ["vehicle_arrived", "passenger_alighted", "passenger_boarded", "vehicle_departed"]
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    vehicle_id: str  # the vehicle that drove most between 09:30 and 10:30
    vehicle_name: str

    async def replay(self, **params: Any) -> httpx.Response:
        query = {"region_id": self.region, "vehicle_id": self.vehicle_id, "date": "2026-10-05"}
        return await self.http.get(REPLAY, params={**query, **params})


async def simulate_two_hours() -> None:
    wall = [0.0]
    runtime = SimulationRuntime(
        get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=lambda: wall[0]
    )
    await runtime.load()
    for _ in range(13):  # the first tick, then 12 ticks of 10 simulated minutes
        await runtime.tick()
        wall[0] += 10


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None
    await simulate_two_hours()
    # Which vehicle is busy then depends on dispatch, so take the busiest one.
    window = (MONDAY_9AM + timedelta(minutes=30), MONDAY_9AM + timedelta(minutes=90))
    async with get_sessionmaker()() as session:
        busiest = (
            await session.execute(
                select(TripRow.vehicle_id, VehicleRow.display_name)
                .join(VehicleRow, VehicleRow.id == TripRow.vehicle_id)
                .where(TripRow.region_id == dj)
                .where(TripRow.started_at >= window[0], TripRow.started_at < window[1])
                .group_by(TripRow.vehicle_id, VehicleRow.display_name)
                .order_by(func.count().desc(), VehicleRow.display_name)
                .limit(1)
            )
        ).one()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            password = get_settings().demo_password_region.get_secret_value()
            await api_login(http, "demo.region", password)
            yield Api(http, dj, busiest[0], busiest[1])
    await dispose_engine()


def _at(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


async def test_a_window_in_the_regions_time_with_trips_events_and_path(api: Api) -> None:
    response = await api.replay(start_time="09:30", minutes=60)

    assert response.status_code == 200, response.text
    replay = response.json()
    start, end = _at(replay["start"]), _at(replay["end"])
    assert (start.isoformat(), end.isoformat()) == (
        "2026-10-05T00:30:00+00:00",  # 09:30 in Seoul
        "2026-10-05T01:30:00+00:00",
    )
    trips = replay["trips"]
    assert trips and {trip["vehicle_id"] for trip in trips} == {api.vehicle_id}
    assert all(_at(t["started_at"]) < end and _at(t["ended_at"]) > start for t in trips)
    assert all(trip["vehicle_name"] == api.vehicle_name and trip["driver_name"] for trip in trips)
    assert replay["distance_m"] == sum(trip["distance_m"] for trip in trips) > 0
    assert replay["driver_ids"] == list(dict.fromkeys(trip["driver_id"] for trip in trips))
    events = replay["events"]
    assert events and {event["type"] for event in events} <= set(TIMELINE)
    assert all(start <= _at(event["ts"]) < end for event in events)
    order = [(_at(event["ts"]), TIMELINE.index(event["type"])) for event in events]
    assert order == sorted(order)  # in time; within a second: arrive, off, on, depart
    assert all(event["stop_id"] for event in events)
    boarded = [event for event in events if event["type"] == "passenger_boarded"]
    assert all(pid.startswith("DJ") for event in boarded for pid in event["passenger_ids"])
    departed = [event for event in events if event["type"] == "vehicle_departed"]
    assert departed and all(event["params"]["next_stop"] for event in departed)
    times = [_at(point["ts"]) for point in replay["path"]]  # as times: "...30Z" < "...30.5Z"
    assert len(times) >= 2 * len(trips) and times == sorted(times)


async def test_the_window_is_30_minutes_unless_given(api: Api) -> None:
    response = await api.replay(start_time="10:00")

    assert response.status_code == 200, response.text
    window = _at(response.json()["end"]) - _at(response.json()["start"])
    assert window.total_seconds() == 30 * 60


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"start_time": "09:00", "minutes": 0}, "minutes", "greater_than_equal"),
        ({"start_time": "09:00", "minutes": 1441}, "minutes", "less_than_equal"),
        ({"start_time": "25:00"}, "start_time", "time_parsing"),
        ({"start_time": "09:00", "date": "5 Oct"}, "date", "date_from_datetime_parsing"),
        ({}, "start_time", "missing"),
    ],
    ids=["too_short", "too_long", "bad_time", "bad_date", "no_time"],
)
async def test_wrong_windows_get_field_errors(
    api: Api, params: dict[str, Any], field: str, code: str
) -> None:
    response = await api.replay(**params)

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors


async def test_an_unknown_vehicle_is_not_found(api: Api) -> None:
    response = await api.replay(vehicle_id="no-such-vehicle", start_time="09:00")

    assert response.status_code == 404
