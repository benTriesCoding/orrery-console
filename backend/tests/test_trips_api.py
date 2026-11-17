"""Trip history over HTTP (Phase 5.4, requirements 7.2, FR-OPS-10..14).

Two simulated hours (Monday 2026-10-05 from 09:00 Seoul time) give the trips. Covered:
region-local dates, filters, the "DB search" by stop, passenger and driver, sorting,
the labels each row carries, and the Excel export. Permissions are in
test_access_matrix.py, provider behaviour in tests/contract/.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from openpyxl import load_workbook

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from tests.factories import api_login

TRIPS = f"{API_V1_PREFIX}/trips"
SEOUL = ZoneInfo("Asia/Seoul")
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=SEOUL).astimezone(UTC)
MONDAY = {"date_from": "2026-10-05", "date_to": "2026-10-05"}


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        await api_login(self.http, f"demo.{role}", password)

    async def trips(self, **params: Any) -> list[dict[str, Any]]:
        response = await self.http.get(
            TRIPS, params={"region_id": self.region, "page_size": 100, **MONDAY, **params}
        )
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items


async def _simulate_two_hours() -> None:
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
    await _simulate_two_hours()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj)
    await dispose_engine()


def _local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).astimezone(SEOUL)


async def test_trips_of_a_day_newest_first_with_labels(api: Api) -> None:
    await api.login("region")

    trips = await api.trips()
    other_day = await api.trips(date_from="2026-10-06", date_to="2026-10-06")
    everything = await api.http.get(TRIPS, params={"region_id": api.region})

    assert len(trips) > 20 and other_day == []
    assert everything.json()["total"] == len(trips)  # no dates: the whole history
    starts = [trip["started_at"] for trip in trips]
    assert starts == sorted(starts, reverse=True)
    assert all(_local(trip["started_at"]).date().isoformat() == "2026-10-05" for trip in trips)
    assert {trip["operator_name"] for trip in trips} == {"Hanbit Transit"}
    assert all(trip["vehicle_name"] and trip["driver_name"] for trip in trips)
    carrying = [trip for trip in trips if trip["call_ids"]]
    assert carrying and all(trip["passenger_ids"] for trip in carrying)
    assert all(pid.startswith("DJ") for trip in carrying for pid in trip["passenger_ids"])


async def test_filters_search_and_sort(api: Api) -> None:
    await api.login("operator")
    trips = await api.trips()
    stops = (
        await api.http.get(
            f"{API_V1_PREFIX}/stops", params={"region_id": api.region, "page_size": 100}
        )
    ).json()["items"]
    codes = {stop["id"]: stop["code"] for stop in stops}
    korean = {stop["id"]: stop["name"]["ko"] for stop in stops}
    sample = next(trip for trip in trips if trip["passenger_ids"])
    rider = sample["passenger_ids"][0]

    by_vehicle = await api.trips(vehicle_id=sample["vehicle_id"])
    by_rider = await api.trips(q=rider.lower(), q_field="passenger")
    by_driver = await api.trips(q=sample["driver_name"], q_field="driver")
    by_stop_name = await api.trips(q=korean[sample["from_stop_id"]], q_field="stop")
    anywhere = await api.trips(q=rider)
    shortest_first = await api.trips(sort="distance_m:asc")

    assert by_vehicle and {trip["vehicle_id"] for trip in by_vehicle} == {sample["vehicle_id"]}
    assert sample["id"] in {trip["id"] for trip in by_rider}
    assert all(rider in trip["passenger_ids"] for trip in by_rider)
    assert all(trip["driver_name"] == sample["driver_name"] for trip in by_driver)
    assert sample["id"] in {trip["id"] for trip in by_stop_name}
    assert all(
        korean[sample["from_stop_id"]] in (korean[t["from_stop_id"]], korean[t["to_stop_id"]])
        for t in by_stop_name
    )
    assert {trip["id"] for trip in by_rider} <= {trip["id"] for trip in anywhere}
    distances = [trip["distance_m"] for trip in shortest_first]
    assert distances == sorted(distances)
    assert all(codes[trip["from_stop_id"]].startswith("DJ") for trip in trips)


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"q_field": "plate"}, "q_field", "enum"),
        ({"sort": "vehicle_name:asc"}, "sort", "invalid_sort"),
        ({"date_from": "2026-10-05", "date_to": None}, "date_to", "missing"),
    ],
)
async def test_bad_trip_parameters_are_422(
    api: Api, params: dict[str, Any], field: str, code: str
) -> None:
    await api.login("counselor")
    query = {key: value for key, value in params.items() if value is not None}

    response = await api.http.get(TRIPS, params={"region_id": api.region, **query})

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert (error["field"], error["code"]) == (field, code)


async def test_export_matches_the_list(api: Api) -> None:
    await api.login("admin")
    trips = await api.trips(sort="started_at:asc")

    response = await api.http.get(
        f"{TRIPS}/export",
        params={"region_id": api.region, "sort": "started_at:asc", **MONDAY},
        headers={"Accept-Language": "ko"},
    )

    assert response.status_code == 200
    assert 'filename="trips_DJ_' in response.headers["content-disposition"]
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == (
        "번호",
        "호차",
        "날짜",
        "운수사",
        "기사",
        "출발 시각",
        "도착 시각",
        "거리(km)",
        "출발 정류장",
        "도착 정류장",
        "승객 ID",
    )
    assert len(rows) == len(trips) + 1
    first, data = trips[0], rows[1]
    assert data[0] == 1 and data[1] == first["vehicle_name"]
    assert data[2] == datetime(2026, 10, 5)  # the local date, as an Excel date
    assert data[5] == _local(first["started_at"]).replace(tzinfo=None)
    assert data[7] == round(first["distance_m"] / 1000, 2)
    assert str(data[8]).startswith("DJ")  # code, then the stop's Korean name
    assert data[10] == (", ".join(first["passenger_ids"]) or None)
