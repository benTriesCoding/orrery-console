"""Operating rules over HTTP (Phase 8.1, FR-OPS-15).

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/.
Here: one row per operator (stored rules or the requirements 9.1 defaults), saving with audit
entries and "last modified", range checks, operator accounts limited to their own
operator, and a save reaching the running simulation.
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
from app.providers.mock.models import OperatorRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

RULES = f"{API_V1_PREFIX}/operating-rules"
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
SEEDED = {
    "max_wait_s": 3600,
    "max_detour_pct": 50,
    "arrival_notice_s": 180,
    "arrival_notice_m": 500,
}


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    other: str  # a second operator without stored rules
    runtime: SimulationRuntime
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def rows(self) -> httpx.Response:
        return await self.http.get(RULES, params={"region_id": self.region})

    async def put(self, operator_id: str, **changes: Any) -> httpx.Response:
        return await self.http.put(
            f"{RULES}/{operator_id}",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json={**SEEDED, **changes},
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        hanbit = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert hanbit is not None
        other = OperatorRow(
            region_id=dj,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        runtime = SimulationRuntime(
            get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=lambda: 0.0
        )
        await runtime.load()
        get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, hanbit, other.id, runtime)
    await dispose_engine()


async def _audit() -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity == "operating_rules")
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def test_every_operator_is_listed_with_its_rules_or_the_defaults(api: Api) -> None:
    await api.login("counselor")

    response = await api.rows()

    assert response.status_code == 200, response.text
    hanbit, other = response.json()  # by operator name
    assert (hanbit["operator_name"], hanbit["is_default"]) == ("Hanbit Transit", False)
    assert {key: hanbit[key] for key in SEEDED} == SEEDED  # the seeded rules
    assert hanbit["updated_at"] is not None and hanbit["updated_by"] is None  # seeded, not saved
    assert (other["operator_id"], other["is_default"]) == (api.other, True)
    assert {key: other[key] for key in SEEDED} == SEEDED  # requirements 9.1 defaults
    assert (other["updated_at"], other["updated_by_name"]) == (None, None)


async def test_saving_stores_audits_and_shows_who_changed_them(api: Api) -> None:
    await api.login("admin")

    changed = await api.put(api.hanbit, max_wait_s=1800, max_detour_pct=30)
    unchanged = await api.put(api.hanbit, max_wait_s=1800, max_detour_pct=30)
    first = await api.put(api.other)  # the defaults, stored for the first time
    rows = (await api.rows()).json()
    entries = await _audit()

    assert changed.status_code == 200, changed.text
    saved = changed.json()
    assert (saved["max_wait_s"], saved["max_detour_pct"], saved["is_default"]) == (1800, 30, False)
    assert saved["updated_by_name"] == "Demo Admin" and saved["updated_at"] is not None
    assert unchanged.json()["updated_at"] == saved["updated_at"]  # nothing changed: untouched
    assert first.status_code == 200 and first.json()["is_default"] is False
    assert [row["is_default"] for row in rows] == [False, False]
    assert rows[0]["updated_by_name"] == "Demo Admin"
    assert [entry.action for entry in entries] == ["update", "create"]
    assert (entries[0].before, entries[0].after) == (
        {"max_wait_s": 3600, "max_detour_pct": 50},
        {"max_wait_s": 1800, "max_detour_pct": 30},
    )
    assert entries[1].after == {"operator_id": api.other, **SEEDED}


async def test_a_save_reaches_the_running_simulation(api: Api) -> None:
    await api.login("admin")

    response = await api.put(api.hanbit, max_wait_s=900, max_detour_pct=20)
    before_tick = api.runtime.rules_for(api.region, api.hanbit)
    await api.runtime.tick()
    after_tick = api.runtime.rules_for(api.region, api.hanbit)

    assert response.status_code == 200, response.text
    assert before_tick is not None and before_tick.max_wait_s == 3600
    assert after_tick is not None and (after_tick.max_wait_s, after_tick.max_detour_pct) == (
        900,
        20,
    )


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"max_wait_s": 299}, "max_wait_s", "greater_than_equal"),
        ({"max_wait_s": 7201}, "max_wait_s", "less_than_equal"),
        ({"max_detour_pct": 201}, "max_detour_pct", "less_than_equal"),
        ({"arrival_notice_s": -1}, "arrival_notice_s", "greater_than_equal"),
        ({"arrival_notice_m": 5001}, "arrival_notice_m", "less_than_equal"),
    ],
    ids=["wait-low", "wait-high", "detour-high", "notice-s-low", "notice-m-high"],
)
async def test_values_outside_the_ranges_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.put(api.hanbit, **changes)

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors


async def test_operator_accounts_see_only_their_own_operator(api: Api) -> None:
    await api.login("operator")

    rows = await api.rows()
    await api.login("admin")
    unknown = await api.put("no-such-operator")

    assert [row["operator_id"] for row in rows.json()] == [api.hanbit]
    assert unknown.status_code == 404
