"""Administration > Service suspensions over HTTP (Phase 11.6, FR-ADM-02/03).

Registering with the checks on dates, times and targets; the list with its tabs, filters,
search and who registered; editing (only the fields sent, ended ones stay); what is in
effect now for the dashboard; audit entries; and a new suspension reaching the running
simulation. Provider behaviour is in tests/contract/; permissions per role in
test_access_matrix.py.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker, new_id, utcnow
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.models import SuspensionRow
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from simulator.kinds import BookingType
from tests.factories import api_login

SUSPENSIONS = f"{API_V1_PREFIX}/suspensions"


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def post(self, **changes: Any) -> httpx.Response:
        today = _today()
        body = {
            "title": "Bridge works",
            "scope_type": "region",
            "inactive_type": "all_service",
            "date_from": today.isoformat(),
            "date_to": (today + timedelta(days=2)).isoformat(),
        }
        return await self.http.post(
            SUSPENSIONS,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json={**body, **changes},
        )

    async def patch(self, suspension_id: str, **body: Any) -> httpx.Response:
        return await self.http.patch(
            f"{SUSPENSIONS}/{suspension_id}",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )

    async def ids(self, **params: str) -> list[str]:
        response = await self.http.get(SUSPENSIONS, params={"region_id": self.region, **params})
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    async def stop_id(self, code: str) -> str:
        response = await self.http.get(
            f"{API_V1_PREFIX}/stops", params={"region_id": self.region, "q": code}
        )
        return str(next(i["id"] for i in response.json()["items"] if i["code"] == code))


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        await session.commit()
    assert dj is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj)
    await dispose_engine()


async def _audit() -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity == "suspension")
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def _ended(region_id: str) -> str:
    """A suspension that ended last month (registered before; the API cannot make one)."""
    last_month = _today() - timedelta(days=30)
    async with get_sessionmaker()() as session:
        row = SuspensionRow(
            id=new_id(),
            region_id=region_id,
            title="Last month's works",
            scope_type="region",
            target_ids=[],
            inactive_type="on_demand",
            date_from=last_month,
            date_to=last_month,
            weekdays=[],
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(row)
        await session.commit()
        return row.id


async def test_suspensions_are_registered_listed_and_audited(api: Api) -> None:
    await api.login("admin")
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    stop = await api.stop_id("DJ5")

    region = await api.post()
    later = await api.post(
        title="Market at DJ5",
        scope_type="stop",
        target_ids=[stop],
        inactive_type="reservation",
        date_from=tomorrow,
        date_to=tomorrow,
        time_from="22:00",
        time_to="26:00",
        weekdays=[3, 3],
    )
    ended = await _ended(api.region)

    assert region.status_code == 201, region.text
    assert later.status_code == 201, later.text
    body = later.json()
    assert (body["status"], body["weekdays"], body["created_by_name"]) == (
        "planned",
        [3],
        "Demo Admin",
    )
    assert region.json()["status"] == "active"
    assert await api.ids() == [body["id"], region.json()["id"], ended]  # latest period first
    assert await api.ids(status="active") == [region.json()["id"]]
    assert await api.ids(status="ended") == [ended]
    assert await api.ids(scope_type="stop", inactive_type="reservation") == [body["id"]]
    assert await api.ids(q="market") == [body["id"]]
    assert await api.ids(sort="date_from:asc") == [ended, region.json()["id"], body["id"]]
    bad = await api.http.get(SUSPENSIONS, params={"region_id": api.region, "status": "soon"})
    assert bad.status_code == 422
    entries = await _audit()
    assert [(entry.action, entry.entity_id) for entry in entries] == [
        ("create", region.json()["id"]),
        ("create", body["id"]),
    ]


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"date_from": "2020-01-01"}, [("date_from", "date_in_past")]),
        (
            {"date_to": "2020-01-01"},
            [("date_to", "date_in_past"), ("date_to", "date_order")],
        ),
        ({"time_from": "10:00"}, [("time_to", "time_pair")]),
        ({"time_from": "10:00", "time_to": "10:00"}, [("time_to", "time_order")]),
        ({"scope_type": "stop"}, [("target_ids", "missing")]),
        ({"target_ids": ["x"]}, [("target_ids", "region_targets")]),
        (
            {"scope_type": "vehicle", "target_ids": ["no-such"]},
            [("target_ids.0", "unknown_target")],
        ),
        ({"weekdays": [7]}, [("weekdays.0", "less_than_equal")]),
        (
            {"time_from": "30:00", "time_to": "31:00"},
            [("time_from", "string_pattern_mismatch"), ("time_to", "string_pattern_mismatch")],
        ),
        ({"title": ""}, [("title", "string_too_short")]),
    ],
)
async def test_bad_suspensions_are_field_errors(
    api: Api, changes: dict[str, Any], errors: list[tuple[str, str]]
) -> None:
    await api.login("admin")

    response = await api.post(**changes)

    assert response.status_code == 422, response.text
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == errors
    assert await _audit() == []


async def test_editing_changes_only_what_is_sent_and_ended_ones_stay(api: Api) -> None:
    await api.login("admin")
    created = (await api.post()).json()
    ended = await _ended(api.region)

    edited = await api.patch(created["id"], title="Bridge works (longer)", weekdays=[0, 1])
    unchanged = await api.patch(created["id"], title="Bridge works (longer)")
    closed = await api.patch(ended, title="Too late")
    backwards = await api.patch(created["id"], date_to="2020-01-01")
    missing = await api.patch("no-such-suspension", title="x")

    assert edited.status_code == 200, edited.text
    assert (edited.json()["title"], edited.json()["weekdays"]) == ("Bridge works (longer)", [0, 1])
    assert edited.json()["date_to"] == created["date_to"]  # untouched
    assert unchanged.status_code == 200
    assert closed.status_code == 409
    assert closed.json()["type"] == "urn:orrery:problem:suspension-ended"
    assert backwards.status_code == 422
    assert missing.status_code == 404
    first, second = await _audit()
    assert (second.action, second.before["title"], second.after["title"]) == (  # type: ignore[index]
        "update",
        "Bridge works",
        "Bridge works (longer)",
    )
    assert first.action == "create"


async def test_the_dashboard_sees_what_is_in_effect_now(api: Api) -> None:
    await api.login("admin")
    weekday = _today().weekday()
    now_on = (await api.post(title="Now")).json()
    await api.post(title="Another weekday", weekdays=[(weekday + 1) % 7])
    tomorrow = (_today() + timedelta(days=1)).isoformat()
    await api.post(title="Tomorrow", date_from=tomorrow, date_to=tomorrow)

    await api.login("counselor")  # dashboard.view, no administration
    in_effect = await api.http.get(f"{SUSPENSIONS}/in-effect", params={"region_id": api.region})
    listed = await api.http.get(SUSPENSIONS, params={"region_id": api.region})

    assert in_effect.status_code == 200
    assert [item["id"] for item in in_effect.json()] == [now_on["id"]]
    assert listed.status_code == 403


async def test_a_new_suspension_reaches_the_running_simulation(api: Api) -> None:
    runtime = SimulationRuntime(
        get_sessionmaker(), seed=42, speed=1, start=datetime.now(UTC), wall=lambda: 0.0
    )
    await runtime.load()
    get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
    await api.login("admin")
    stop = await api.stop_id("DJ5")

    created = await api.post(scope_type="stop", target_ids=[stop], inactive_type="on_demand")
    await runtime.tick()

    assert created.status_code == 201
    async with runtime.engine_for(api.region) as engine:
        assert engine is not None
        found = engine.stop_suspension(stop, BookingType.ON_DEMAND, engine.now)
        assert found is not None and found.title == "Bridge works"
        assert engine.stop_suspension(stop, BookingType.RESERVATION, engine.now) is None
