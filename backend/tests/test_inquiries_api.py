"""Inquiries over HTTP (Phase 8.4, FR-CS-04, FR-PAX-03).

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/.
Here: the list with its filters and search, answering (who and when, audited without the
text) and answering again, a passenger's inquiries, the export, and inquiries written by
the running simulation being stored.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.models import InquiryRow, PassengerRow
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

INQUIRIES = f"{API_V1_PREFIX}/inquiries"
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    rider: PassengerRow
    ids: dict[str, str]  # title -> inquiry ID
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def answer(self, inquiry_id: str, text: str) -> httpx.Response:
        return await self.http.put(
            f"{INQUIRIES}/{inquiry_id}/answer",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json={"answer": text},
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        riders = (
            await session.scalars(select(PassengerRow).order_by(PassengerRow.public_id).limit(2))
        ).all()
        ids = {}
        for hours, (title, kind, rider) in enumerate(
            [
                ("Lost umbrella", "lost_item", riders[0]),
                ("Charged twice", "payment", riders[0]),
                ("Service hours", "usage", riders[1]),
            ]
        ):
            row = InquiryRow(
                region_id=dj,
                passenger_id=rider.id,
                type=kind,
                title=title,
                body="Invented test text.",
                status="pending",
                created_at=MONDAY_9AM + timedelta(hours=hours),
                updated_at=MONDAY_9AM + timedelta(hours=hours),
            )
            session.add(row)
            await session.flush()
            ids[title] = row.id
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, riders[0], ids)
    await dispose_engine()


async def test_list_filters_and_searches(api: Api) -> None:
    await api.login("region")

    every = await api.get(INQUIRIES)
    lost = await api.get(INQUIRIES, type="lost_item")
    by_title = await api.get(INQUIRIES, q="charged", q_field="title")
    by_rider = await api.get(INQUIRIES, q=api.rider.public_id, q_field="passenger")
    monday = await api.get(INQUIRIES, date_from="2026-10-05", date_to="2026-10-05")

    assert every.status_code == 200, every.text
    titles = [item["title"] for item in every.json()["items"]]
    assert titles == ["Service hours", "Charged twice", "Lost umbrella"]  # newest first
    assert every.json()["items"][1]["passenger_public_id"] == api.rider.public_id
    assert [item["title"] for item in lost.json()["items"]] == ["Lost umbrella"]
    assert [item["title"] for item in by_title.json()["items"]] == ["Charged twice"]
    assert by_rider.json()["total"] == 2
    assert monday.json()["total"] == 3


async def test_answering_records_who_and_when_and_can_be_redone(api: Api) -> None:
    await api.login("counselor")
    inquiry_id = api.ids["Lost umbrella"]

    empty = await api.answer(inquiry_id, "")
    first = await api.answer(inquiry_id, "We found it at the depot.")
    await api.login("admin")
    second = await api.answer(inquiry_id, "It will be at the depot until Friday.")
    answered = await api.get(INQUIRIES, status="answered")
    async with get_sessionmaker()() as session:
        entries = (
            await session.scalars(
                select(AuditLogRow)
                .where(AuditLogRow.entity_id == inquiry_id)
                .order_by(AuditLogRow.ts)
            )
        ).all()

    assert empty.status_code == 422
    assert first.status_code == 200, first.text
    assert (first.json()["status"], first.json()["answered_by_name"]) == (
        "answered",
        "Demo Counselor",
    )
    assert first.json()["answered_at"] is not None
    assert second.json()["answer"] == "It will be at the depot until Friday."
    assert second.json()["answered_by_name"] == "Demo Admin"
    assert [item["id"] for item in answered.json()["items"]] == [inquiry_id]
    assert [entry.action for entry in entries] == ["update", "update"]
    assert entries[0].after is not None and entries[0].after["answer"] == "[redacted]"
    assert entries[0].after["status"] == "answered"


async def test_a_passengers_inquiries(api: Api) -> None:
    await api.login("counselor")

    own = await api.get(f"{API_V1_PREFIX}/passengers/{api.rider.id}/inquiries")
    missing = await api.get(f"{API_V1_PREFIX}/passengers/nobody/inquiries")
    one = await api.get(f"{INQUIRIES}/{api.ids['Service hours']}")
    unknown = await api.get(f"{INQUIRIES}/no-such-inquiry")

    assert own.status_code == 200, own.text
    assert [item["title"] for item in own.json()["items"]] == ["Charged twice", "Lost umbrella"]
    assert missing.status_code == 404
    assert one.status_code == 200 and one.json()["body"] == "Invented test text."
    assert unknown.status_code == 404


async def test_export_has_localized_headers(api: Api) -> None:
    await api.login("admin")

    english = await api.http.get(
        f"{INQUIRIES}/export", params={"region_id": api.region}, headers={"Accept-Language": "en"}
    )
    korean = await api.http.get(
        f"{INQUIRIES}/export", params={"region_id": api.region}, headers={"Accept-Language": "ko"}
    )

    assert english.status_code == 200, english.text
    assert 'filename="inquiries_DJ_' in english.headers["content-disposition"]
    sheet = load_workbook(BytesIO(english.content)).active
    assert sheet is not None
    header, first, *_ = list(sheet.iter_rows(values_only=True))
    assert header == (
        "No.",
        "Received",
        "Passenger ID",
        "Type",
        "Title",
        "Status",
        "Answered",
        "Answered by",
    )
    assert (first[3], first[4], first[5]) == (
        "Using the service",
        "Service hours",
        "Waiting for an answer",
    )
    korean_sheet = load_workbook(BytesIO(korean.content)).active
    assert korean_sheet is not None
    assert next(korean_sheet.iter_rows(values_only=True))[:4] == (
        "번호",
        "접수일시",
        "승객 ID",
        "문의 유형",
    )


async def test_the_running_simulation_stores_inquiries(seeded_database: str) -> None:
    wall = [0.0]
    runtime = SimulationRuntime(
        get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=lambda: wall[0]
    )
    await runtime.load()

    for _ in range(3 * 24 * 6):  # three simulated days, one tick per 10 minutes
        wall[0] += 10
        await runtime.tick()
    async with get_sessionmaker()() as session:
        stored = await session.scalar(select(func.count()).select_from(InquiryRow))
        statuses = set((await session.scalars(select(InquiryRow.status))).all())

    assert stored is not None and stored >= 3
    assert statuses == {"pending"}
