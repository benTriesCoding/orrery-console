"""Schedules over HTTP (Phase 6.6, requirements 7.2 GET /schedules/current, FR-OPS-01..03).

The demo seed has one schedule for Hanbit Transit, in effect from 2026-09-01: DJ01-DJ06 from
06:00 to 22:00 on weekdays, DJ01-DJ04 also at weekends, DJ06 with a reserved-service block,
DJ-T without a schedule. Covered: the versions, the schedule in effect on a day with its
blocks, the default day, and the parameter checks. Permissions and operator isolation are in
test_access_matrix.py, provider behaviour in tests/contract/.
"""

from collections import Counter
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.models import VehicleRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import seed_accounts
from tests.factories import api_login

SCHEDULES = f"{API_V1_PREFIX}/schedules"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    vehicles: dict[str, str]  # id -> display name

    async def get(self, path: str, **params: Any) -> httpx.Response:
        query = {"region_id": self.region, "operator_id": self.hanbit}
        return await self.http.get(path, params={**query, **params})


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        hanbit = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert hanbit is not None
        rows = (await session.scalars(select(VehicleRow))).all()
        vehicles = {row.id: row.display_name for row in rows}
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            password = get_settings().demo_password_region.get_secret_value()
            await api_login(http, "demo.region", password)
            yield Api(http, dj, hanbit, vehicles)
    await dispose_engine()


async def test_versions_list_the_seeded_schedule(api: Api) -> None:
    response = await api.get(SCHEDULES)

    assert response.status_code == 200, response.text
    [version] = response.json()
    assert version["operator_id"] == api.hanbit
    assert version["effective_from"] == "2026-09-01"
    assert version["source_file_name"] == "demo-schedule-2026-09.xlsx"
    assert (version["status"], version["timezone"]) == ("active", "Asia/Seoul")
    assert "blocks" not in version


async def test_the_schedule_in_effect_has_every_vehicles_week(api: Api) -> None:
    response = await api.get(f"{SCHEDULES}/current", on="2026-10-05")

    assert response.status_code == 200, response.text
    schedule = response.json()
    assert schedule["effective_from"] == "2026-09-01"
    blocks = schedule["blocks"]
    names = Counter(api.vehicles[block["vehicle_id"]] for block in blocks)
    # Weekdays: 7 blocks each for DJ01-DJ05, 9 for DJ06; weekends: DJ01-DJ04 only.
    assert names == {"DJ01": 49, "DJ02": 49, "DJ03": 49, "DJ04": 49, "DJ05": 35, "DJ06": 45}
    order = [(block["weekday"], block["start_time"]) for block in blocks]
    assert order == sorted(order)
    monday = [
        (block["start_time"], block["end_time"], block["kind"])
        for block in blocks
        if block["weekday"] == 0 and api.vehicles[block["vehicle_id"]] == "DJ01"
    ]
    assert monday == [
        ("06:00", "06:30", "prep_wrapup"),
        ("06:30", "11:00", "in_service"),
        ("11:00", "12:00", "break"),
        ("12:00", "17:00", "in_service"),
        ("17:00", "17:30", "break"),
        ("17:30", "21:30", "in_service"),
        ("21:30", "22:00", "prep_wrapup"),
    ]
    reserved = {api.vehicles[b["vehicle_id"]] for b in blocks if b["kind"] == "reserved_service"}
    assert reserved == {"DJ06"}


async def test_today_is_the_default_day_and_before_the_first_version_is_404(api: Api) -> None:
    today = await api.get(f"{SCHEDULES}/current")
    before = await api.get(f"{SCHEDULES}/current", on="2026-08-31")

    assert today.status_code == 200 and today.json()["effective_from"] == "2026-09-01"
    assert before.status_code == 404
    assert before.json()["type"] == "urn:orrery:problem:not-found"


@pytest.mark.parametrize(
    ("path", "params", "field", "code"),
    [
        ("", {"operator_id": None}, "operator_id", "missing"),
        ("/current", {"operator_id": None}, "operator_id", "missing"),
        ("/current", {"on": "2026-13-01"}, "on", "date_from_datetime_parsing"),
    ],
    ids=["versions_without_operator", "current_without_operator", "bad_day"],
)
async def test_wrong_parameters_are_422(
    api: Api, path: str, params: dict[str, Any], field: str, code: str
) -> None:
    query = {"region_id": api.region, "operator_id": api.hanbit, **params}
    sent = {name: value for name, value in query.items() if value is not None}

    response = await api.http.get(f"{SCHEDULES}{path}", params=sent)

    assert response.status_code == 422, response.text
    assert (field, code) in {(e["field"], e["code"]) for e in response.json()["errors"]}


async def test_an_unknown_operator_is_404(api: Api) -> None:
    for path in ("", "/current"):
        response = await api.get(f"{SCHEDULES}{path}", operator_id="no-such-operator")
        assert response.status_code == 404, path
