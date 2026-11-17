"""Passengers over HTTP (Phase 8.2, FR-PAX-01..03).

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/.
Here: masked contact data for everyone (also administrators), filters and the search by
phone digits, the passenger's calls with labels, the audited reveal, and the export.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.models import CallRow, PassengerRow, StopRow
from app.providers.mock.refs import region_id_by_code
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

PASSENGERS = f"{API_V1_PREFIX}/passengers"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    rider: PassengerRow  # DJ000001 with two calls
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def reveal(self, passenger_id: str) -> httpx.Response:
        return await self.http.post(
            f"{PASSENGERS}/{passenger_id}/reveal",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        rider = await session.scalar(
            select(PassengerRow).where(PassengerRow.public_id == "DJ000001")
        )
        assert rider is not None
        rider.phone, rider.email = "010-0000-1001", "rider.one@example.com"
        stops = (await session.scalars(select(StopRow.id).order_by(StopRow.code).limit(2))).all()
        for hour in (1, 2):
            session.add(
                CallRow(
                    region_id=dj,
                    passenger_id=rider.id,
                    booking_type="on_demand",
                    channel="app",
                    requested_at=datetime(2026, 10, 5, hour, tzinfo=UTC),
                    pickup_stop_id=stops[0],
                    dropoff_stop_id=stops[1],
                    party_size=1,
                    status="completed",
                )
            )
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, rider)
    await dispose_engine()


def _rows(response: httpx.Response) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


async def test_list_filters_searches_and_always_masks(api: Api) -> None:
    await api.login("admin")  # has pii.reveal, still sees masked values here

    every = await api.get(PASSENGERS)
    minors = await api.get(PASSENGERS, is_minor="true")
    staff = await api.get(PASSENGERS, signup_type="staff_registered")
    by_phone = await api.get(PASSENGERS, q="0000 1001", q_field="phone")
    by_id = await api.get(PASSENGERS, q="dj000001")
    by_letters = await api.get(PASSENGERS, q="abc", q_field="phone")
    oldest = await api.get(PASSENGERS, sort="signed_up_at:asc", page_size=10)

    assert every.status_code == 200, every.text
    assert every.json()["total"] == 300
    signed_up = [item["signed_up_at"] for item in every.json()["items"]]
    assert signed_up == sorted(signed_up, reverse=True)  # newest first
    assert minors.json()["total"] == 15  # exactly 5 % (D-025)
    assert {item["signup_type"] for item in staff.json()["items"]} == {"staff_registered"}
    (found,) = by_phone.json()["items"]
    assert (found["public_id"], found["phone"], found["email"]) == (
        "DJ000001",
        "010-****-1001",
        "ri***@example.com",
    )
    assert [item["public_id"] for item in by_id.json()["items"]] == ["DJ000001"]
    assert by_letters.json()["total"] == 0
    dates = [item["signed_up_at"] for item in oldest.json()["items"]]
    assert dates == sorted(dates)


async def test_order_ties_and_narrowed_lists_stay_in_the_region(api: Api) -> None:
    """Riders who signed up at the same time are listed by public ID, highest first (the
    index's order, D-185). A search or filter reads the table instead of the region's index
    (D-185) and must still find only the region's riders: both regions have a rider 000001."""
    async with get_sessionmaker()() as session:
        for public_id in ("DJ000002", "DJ000003"):
            row = await session.scalar(
                select(PassengerRow).where(PassengerRow.public_id == public_id)
            )
            assert row is not None
            row.signed_up_at = datetime(2026, 10, 20, tzinfo=UTC)
        assert await session.scalar(
            select(PassengerRow.id)
            .where(PassengerRow.public_id.like("%000001"))
            .where(PassengerRow.region_id != api.region)
        )
        await session.commit()
    await api.login("admin")

    newest = await api.get(PASSENGERS, page_size=10)
    searched = await api.get(PASSENGERS, q="000001", q_field="public_id")
    filtered = await api.get(PASSENGERS, status="active", page_size=100)

    assert [item["public_id"] for item in newest.json()["items"][:2]] == ["DJ000003", "DJ000002"]
    assert [item["public_id"] for item in searched.json()["items"]] == ["DJ000001"]
    assert all(item["public_id"].startswith("DJ") for item in filtered.json()["items"])
    assert filtered.json()["total"] <= 300


async def test_detail_and_calls_with_labels(api: Api) -> None:
    await api.login("counselor")

    detail = await api.get(f"{PASSENGERS}/{api.rider.id}")
    calls = await api.get(f"{PASSENGERS}/{api.rider.id}/calls")
    missing = await api.get(f"{PASSENGERS}/no-such-passenger/calls")

    assert detail.status_code == 200 and detail.json()["phone"] == "010-****-1001"
    assert calls.status_code == 200, calls.text
    items = calls.json()["items"]
    assert [item["requested_at"] for item in items] == [
        "2026-10-05T02:00:00Z",
        "2026-10-05T01:00:00Z",
    ]
    assert {item["passenger_public_id"] for item in items} == {"DJ000001"}
    assert {item["passenger_phone_last4"] for item in items} == {"1001"}
    assert missing.status_code == 404


async def test_reveal_shows_the_contact_and_is_audited(api: Api) -> None:
    await api.login("admin")

    revealed = await api.reveal(api.rider.id)
    async with get_sessionmaker()() as session:
        entries = (
            await session.scalars(select(AuditLogRow).where(AuditLogRow.action == "pii_reveal"))
        ).all()
    await api.login("counselor")  # no pii.reveal
    refused = await api.reveal(api.rider.id)

    assert revealed.status_code == 200, revealed.text
    assert revealed.json() == {"email": "rider.one@example.com", "phone": "010-0000-1001"}
    (entry,) = entries
    assert (entry.entity, entry.entity_id) == ("passenger", api.rider.id)
    assert entry.after == {"fields": ["email", "phone"]}  # the names, never the values
    assert refused.status_code == 403


async def test_export_has_localized_headers_and_masked_contacts(api: Api) -> None:
    await api.login("admin")

    english = await api.http.get(
        f"{PASSENGERS}/export",
        params={"region_id": api.region, "q": "DJ000001"},
        headers={"Accept-Language": "en"},
    )
    korean = await api.http.get(
        f"{PASSENGERS}/export",
        params={"region_id": api.region, "q": "DJ000001"},
        headers={"Accept-Language": "ko"},
    )

    assert english.status_code == 200, english.text
    assert 'filename="passengers_DJ_' in english.headers["content-disposition"]
    header, row = _rows(english)
    assert header == (
        "No.",
        "Signed up",
        "Passenger ID",
        "Nickname",
        "Minor",
        "Sign-up type",
        "Email",
        "Phone",
    )
    assert (row[2], row[6], row[7]) == ("DJ000001", "ri***@example.com", "010-****-1001")
    assert row[4] in ("Y", "N")
    assert _rows(korean)[0][:4] == ("번호", "가입일시", "승객 ID", "닉네임")
