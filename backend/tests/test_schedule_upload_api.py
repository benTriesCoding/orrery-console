"""Schedule upload and scheduled changes over HTTP (Phase 11.4, FR-OPS-04, FR-ADM-01).

The template (filled with the schedule in effect), checking a filled-in file, registering it
as a scheduled change, and applying it at its time (app/admin/apply.py): the operator's new
schedule, the simulation following it, and a change that fails. Reading the file itself is
in test_schedule_files.py; permissions per role in test_access_matrix.py.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import select, update

from app.admin.apply import apply_due_changes
from app.admin.runner import ChangeRunner
from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.schedule_files import TemplateRow, build_template
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.models import OperatorRow, VehicleRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.schemas.enums import ScheduleBlockKind
from app.seed import seed_accounts
from app.store.models import AuditLogRow, ScheduledChangeRow
from tests.factories import api_login

SCHEDULES = f"{API_V1_PREFIX}/schedules"
CHANGES = f"{API_V1_PREFIX}/scheduled-changes"
WEEK = [
    TemplateRow("DJ01", day, "07:00", "19:00", ScheduleBlockKind.IN_SERVICE) for day in range(7)
] + [TemplateRow("DJ02", 0, "08:00", "12:00", ScheduleBlockKind.FIXED_ROUTE)]


def xlsx(rows: list[TemplateRow], vehicles: list[str] | None = None) -> bytes:
    return build_template("en", vehicles or ["DJ01", "DJ02"], rows)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def check(self, content: bytes) -> httpx.Response:
        return await self.http.post(
            f"{SCHEDULES}/check",
            params={"region_id": self.region, "operator_id": self.hanbit},
            headers={CSRF_HEADER: self.csrf},
            files={"file": ("week.xlsx", content)},
        )

    async def register(self, content: bytes, **form: Any) -> httpx.Response:
        data = {
            "change_type": "schedule",
            "operator_id": self.hanbit,
            "apply_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
            "reason": "Winter timetable",
            **form,
        }
        return await self.http.post(
            CHANGES,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            data=data,
            files={"file": ("winter.xlsx", content)},
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        hanbit = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert hanbit is not None
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, hanbit)
    await dispose_engine()


async def _make_due(change_id: str) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(ScheduledChangeRow)
            .where(ScheduledChangeRow.id == change_id)
            .values(apply_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()


async def test_the_template_holds_the_schedule_in_effect_in_the_users_language(api: Api) -> None:
    await api.login("operator")  # operations.view is enough to download it

    response = await api.http.get(
        f"{SCHEDULES}/template",
        params={"region_id": api.region, "operator_id": api.hanbit},
        headers={"Accept-Language": "ko"},
    )

    assert response.status_code == 200
    assert 'filename="schedule_DJ_' in response.headers["content-disposition"]
    book = load_workbook(BytesIO(response.content))
    sheet = book["Schedule"]
    assert [cell.value for cell in sheet[1]] == ["호차", "요일", "시작", "종료", "구분"]
    first = [cell.value for cell in sheet[2]]
    assert first[0] == "DJ01" and first[1] == "월"
    assert sheet.max_row > 7 * 6  # every vehicle, every day of the seeded week


async def test_a_good_file_is_previewed_with_vehicle_ids(api: Api) -> None:
    await api.login("admin")

    response = await api.check(xlsx(WEEK))

    assert response.status_code == 200, response.text
    preview = response.json()
    assert (preview["file_name"], preview["vehicles"], len(preview["blocks"])) == (
        "week.xlsx",
        2,
        8,
    )
    assert preview["blocks"][0]["vehicle_name"] == "DJ01"
    assert preview["blocks"][0]["vehicle_id"]


async def test_a_bad_file_gets_every_problem_by_row(api: Api) -> None:
    await api.login("admin")
    rows = [
        TemplateRow("DJ01", 0, "07:00", "08:00", ScheduleBlockKind.BREAK),
        TemplateRow("DJ99", 0, "07:00", "08:00", ScheduleBlockKind.BREAK),
        TemplateRow("DJ01", 1, "10:00", "09:00", ScheduleBlockKind.BREAK),
    ]

    response = await api.check(xlsx(rows, ["DJ01"]))
    not_xlsx = await api.check(b"plain text")

    assert response.status_code == 422
    fields = [(e["field"], e["code"]) for e in response.json()["errors"]]
    assert ("rows.3.vehicle", "operator_vehicle") in fields
    assert ("rows.4.end", "end_before_start") in fields
    assert not_xlsx.status_code == 422
    assert not_xlsx.json()["errors"][0]["code"] == "file_type"


async def test_a_change_is_registered_then_applied_at_its_time(api: Api) -> None:
    await api.login("admin")

    created = await api.register(xlsx(WEEK))

    assert created.status_code == 201, created.text
    change = created.json()
    assert (change["status"], change["change_type"], change["file_name"]) == (
        "scheduled",
        "schedule",
        "winter.xlsx",
    )
    assert {key: value for key, value in change["summary"].items() if value is not None} == {
        "operator_id": api.hanbit,
        "operator_name": "Hanbit Transit",
        "blocks": 8,
        "vehicles": 2,
    }
    assert change["created_by_name"] == "Demo Admin"
    sessionmaker = get_sessionmaker()
    assert await apply_due_changes(sessionmaker, get_provider(), datetime.now(UTC)) == 0  # not yet

    await _make_due(change["id"])
    assert await apply_due_changes(sessionmaker, get_provider(), datetime.now(UTC)) == 1

    async with sessionmaker() as session:
        row = await session.get(ScheduledChangeRow, change["id"])
        assert row is not None and (row.status, row.failure) == ("applied", None)
        audits = (
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.entity == "scheduled_change")
            )
        ).all()
    assert list(audits) == ["create", "apply"]
    versions = await api.http.get(
        SCHEDULES, params={"region_id": api.region, "operator_id": api.hanbit}
    )
    newest, *older = versions.json()
    assert (newest["source_file_name"], newest["status"]) == ("winter.xlsx", "active")
    assert {version["status"] for version in older} == {"superseded"}
    current = await api.http.get(
        f"{SCHEDULES}/current", params={"region_id": api.region, "operator_id": api.hanbit}
    )
    assert len(current.json()["blocks"]) == 8


async def test_a_change_fails_when_the_fleet_changed_in_the_meantime(api: Api) -> None:
    await api.login("admin")
    created = (await api.register(xlsx(WEEK))).json()
    async with get_sessionmaker()() as session:
        other = OperatorRow(
            region_id=api.region,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.flush()
        await session.execute(
            update(VehicleRow).where(VehicleRow.display_name == "DJ02").values(operator_id=other.id)
        )
        await session.commit()
    await _make_due(created["id"])

    await apply_due_changes(get_sessionmaker(), get_provider(), datetime.now(UTC))

    async with get_sessionmaker()() as session:
        row = await session.get(ScheduledChangeRow, created["id"])
        assert row is not None and (row.status, row.failure) == ("failed", "unknown_vehicle")


@pytest.mark.parametrize(
    ("form", "field", "code"),
    [
        ({"apply_at": "2020-01-01T00:00:00+09:00"}, "apply_at", "apply_in_past"),
        ({"apply_at": "2099-01-01T00:00:00+09:00"}, "apply_at", "apply_too_late"),
        ({"reason": "   "}, "reason", "missing"),
        ({"operator_id": ""}, "operator_id", "missing"),
        ({"change_type": "operating_rules"}, "change_type", "enum"),
    ],
)
async def test_bad_changes_are_field_errors(
    api: Api, form: dict[str, str], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.register(xlsx(WEEK), **form)

    assert response.status_code == 422, response.text
    assert (field, code) in [(e["field"], e["code"]) for e in response.json()["errors"]]
    async with get_sessionmaker()() as session:
        assert (await session.scalars(select(ScheduledChangeRow))).all() == []


async def test_the_background_check_applies_due_changes(api: Api) -> None:
    await api.login("admin")
    created = (await api.register(xlsx(WEEK))).json()
    await _make_due(created["id"])
    runner = ChangeRunner(get_sessionmaker(), get_provider(), interval=3600)

    runner.start()
    try:
        for _ in range(100):
            async with get_sessionmaker()() as session:
                row = await session.get(ScheduledChangeRow, created["id"])
                if row is not None and row.status != "scheduled":
                    break
            await asyncio.sleep(0.05)
    finally:
        await runner.stop()

    assert row is not None and row.status == "applied"
