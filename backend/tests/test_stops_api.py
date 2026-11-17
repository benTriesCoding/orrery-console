"""Placing, moving and editing stops over HTTP (Phase 11.3, FR-MAP-07).

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/;
the simulation's side in test_simulator_stops.py. Here: new stops, edits and moves with
their checks and audit entries, and a change reaching the running simulation.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

STOPS = f"{API_V1_PREFIX}/stops"
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
NEW_STOP: dict[str, Any] = {
    "code": "DJ41",
    "name": {"ko": "새 정류장", "en": "New Stop"},
    "direction_label": {"ko": "", "en": ""},
    "lat": 36.372,
    "lng": 127.356,
    "call_type": "both",
    "category": "new",
    "status": "temporary",
}


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    runtime: SimulationRuntime
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def stop(self, code: str) -> dict[str, Any]:
        response = await self.http.get(
            STOPS, params={"region_id": self.region, "q": code, "q_field": "code"}
        )
        return next(item for item in response.json()["items"] if item["code"] == code)

    async def post(self, **changes: Any) -> httpx.Response:
        return await self.http.post(
            STOPS,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json={**NEW_STOP, **changes},
        )

    async def patch(self, stop_id: str, **body: Any) -> httpx.Response:
        return await self.http.patch(
            f"{STOPS}/{stop_id}",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        await session.commit()
    assert dj is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        runtime = SimulationRuntime(
            get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=lambda: 0.0
        )
        await runtime.load()
        get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, runtime)
    await dispose_engine()


async def _audit() -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity == "stop")
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def test_a_stop_placed_on_the_map_is_stored_audited_and_simulated(api: Api) -> None:
    await api.login("admin")

    created = await api.post()

    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["code"], body["lat"], body["lng"]) == ("DJ41", 36.372, 127.356)
    assert body["direction_label"] is None  # blank languages dropped
    found = await api.http.get(STOPS, params={"region_id": api.region, "q": "새 정류장"})
    assert [item["code"] for item in found.json()["items"]] == ["DJ41"]  # name search
    (entry,) = await _audit()
    assert (entry.action, entry.entity_id) == ("create", body["id"])
    await api.runtime.tick()
    other = await api.stop("DJ1")
    async with api.runtime.engine_for(api.region) as engine:
        assert engine is not None
        engine.estimate(body["id"], other["id"], 1)  # the simulation knows the new stop


async def test_a_stop_is_moved_and_edited_with_only_the_changes_audited(api: Api) -> None:
    await api.login("admin")
    stop = await api.stop("DJ5")

    moved = await api.patch(stop["id"], lat=36.3801, lng=127.3502)
    closed = await api.patch(stop["id"], status="inactive")
    again = await api.patch(stop["id"], status="inactive")

    assert moved.status_code == 200, moved.text
    assert (moved.json()["lat"], moved.json()["lng"]) == (36.3801, 127.3502)
    assert moved.json()["name"] == stop["name"]  # untouched
    assert closed.json()["status"] == "inactive" and again.status_code == 200
    first, second = await _audit()
    assert (first.action, set(first.after or {})) == ("update", {"lat", "lng"})
    assert (second.action, second.after) == ("status_change", {"status": "inactive"})


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"code": "dj1"}, "code", "code_taken"),  # DJ1 exists; case does not matter
        ({"service_area_id": "no-such-area"}, "service_area_id", "unknown_area"),
        ({"name": {"en": "No Korean"}}, "name.ko", "missing"),
        ({"direction_label": {"ja": "北"}}, "direction_label", "enum"),
        ({"lat": 91}, "lat", "less_than_equal"),
        ({"call_type": "bus"}, "call_type", "enum"),
    ],
)
async def test_bad_stops_are_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.post(**changes)

    assert response.status_code == 422, response.text
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == [(field, code)]
    assert await _audit() == []


async def test_editing_keeps_the_code_unique_and_reads_one_stop(api: Api) -> None:
    await api.login("admin")
    stop = await api.stop("DJ5")

    taken = await api.patch(stop["id"], code="DJ6")
    one = await api.http.get(f"{STOPS}/{stop['id']}", params={"region_id": api.region})
    missing = await api.http.get(f"{STOPS}/no-such-stop", params={"region_id": api.region})

    assert taken.status_code == 422
    assert taken.json()["errors"][0]["code"] == "code_taken"
    assert one.status_code == 200 and one.json()["code"] == "DJ5"
    assert missing.status_code == 404


async def test_region_officials_may_not_change_stops(api: Api) -> None:
    await api.login("region")
    stop = await api.stop("DJ5")

    response = await api.patch(stop["id"], lat=36.38)

    assert response.status_code == 403
    assert (await api.stop("DJ5"))["lat"] == stop["lat"]
