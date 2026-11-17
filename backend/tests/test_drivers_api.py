"""Drivers over HTTP (Phase 6.2, requirements 7.2, FR-FLEET-10..12).

Permissions per role and operator isolation are in test_access_matrix.py; provider
behaviour in tests/contract/. Here: list parameters, masked mobile numbers, create, edit
and deactivate with audit entries that hide the driver's name, field errors, and export.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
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
from app.providers.mock.models import VehicleRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

DRIVERS = f"{API_V1_PREFIX}/drivers"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    vehicles: dict[str, str]  # display name -> id
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def send(self, method: str, path: str, body: dict[str, Any]) -> httpx.Response:
        return await self.http.request(
            method,
            path,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )

    def new_driver(self, **changes: Any) -> dict[str, Any]:
        return {
            "operator_id": self.hanbit,
            "name": "Test Driver Eight",
            "phone": "010-0000-0008",
            "default_vehicle_id": self.vehicles["DJ-T"],
            **changes,
        }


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
        vehicles = {row.display_name: row.id for row in rows}
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, hanbit, vehicles)
    await dispose_engine()


async def _audit(entity_id: str) -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity_id == entity_id)
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


def _rows(response: httpx.Response) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


async def test_list_sorts_filters_searches_and_masks(api: Api) -> None:
    await api.login("region")

    every = await api.get(DRIVERS)
    newest_first = await api.get(DRIVERS, sort="name:desc")
    searched = await api.get(DRIVERS, q="서", q_field="name")
    await api.login("admin")
    full = await api.get(DRIVERS, operator_id=api.hanbit, is_active="true")

    assert every.status_code == 200, every.text
    names = [driver["name"] for driver in every.json()["items"]]
    assert every.json()["total"] == 7 and names == sorted(names)
    assert [d["name"] for d in newest_first.json()["items"]] == sorted(names, reverse=True)
    assert {d["name"] for d in searched.json()["items"]} == {"김서윤", "서지연", "최서현"}
    assert every.json()["items"][0]["phone"].startswith("010-****-")  # no pii.reveal
    assert full.json()["total"] == 7 and full.json()["items"][0]["phone"].startswith("010-0000-")


async def test_create_edit_and_deactivate_are_stored_and_audited(api: Api) -> None:
    await api.login("operator")

    created = await api.send("POST", DRIVERS, api.new_driver())
    driver = created.json()
    edited = await api.send("PATCH", f"{DRIVERS}/{driver['id']}", {"default_vehicle_id": None})
    unchanged = await api.send("PATCH", f"{DRIVERS}/{driver['id']}", {"default_vehicle_id": None})
    stopped = await api.send("PATCH", f"{DRIVERS}/{driver['id']}", {"is_active": False})
    inactive = await api.get(DRIVERS, is_active="false")
    entries = await _audit(driver["id"])

    assert created.status_code == 201, created.text
    assert (driver["name"], driver["is_active"]) == ("Test Driver Eight", True)
    assert driver["default_vehicle_id"] == api.vehicles["DJ-T"]
    assert driver["phone"] == "010-****-0008"  # operator accounts have no pii.reveal
    assert edited.status_code == 200 and edited.json()["default_vehicle_id"] is None
    assert edited.json()["name"] == "Test Driver Eight"  # fields not sent keep their value
    assert unchanged.status_code == 200
    assert stopped.status_code == 200 and stopped.json()["is_active"] is False
    assert [d["id"] for d in inactive.json()["items"]] == [driver["id"]]
    assert [entry.action for entry in entries] == ["create", "update", "status_change"]
    created_entry = entries[0].after or {}
    assert (created_entry["name"], created_entry["phone"]) == ("[redacted]", "[redacted]")
    assert entries[2].after == {"is_active": False}


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"operator_id": "no-such-operator"}, "operator_id", "unknown_operator"),
        ({"default_vehicle_id": "no-such-vehicle"}, "default_vehicle_id", "unknown_vehicle"),
        ({"name": ""}, "name", "string_too_short"),
        ({"phone": "call me"}, "phone", "string_pattern_mismatch"),
    ],
)
async def test_invalid_drivers_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.send("POST", DRIVERS, api.new_driver(**changes))

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors


async def test_export_has_localized_headers_and_masked_mobiles(api: Api) -> None:
    await api.login("region")

    english = await api.http.get(
        f"{DRIVERS}/export",
        params={"region_id": api.region, "sort": "name:asc"},
        headers={"Accept-Language": "en"},
    )
    korean = await api.http.get(
        f"{DRIVERS}/export", params={"region_id": api.region}, headers={"Accept-Language": "ko"}
    )

    assert english.status_code == 200, english.text
    assert 'filename="drivers_DJ_' in english.headers["content-disposition"]
    rows = _rows(english)
    assert rows[0] == (
        "No.",
        "Operator",
        "Name",
        "Mobile",
        "Default vehicle",
        "Status",
        "Registered",
    )
    assert len(rows) == 1 + 7
    first = rows[1]
    assert first[1] == "Hanbit Transit" and str(first[3]).startswith("010-****-")
    assert first[5] == "Active"
    assert {row[4] for row in rows[1:]} >= {"DJ01", "DJ06", None}  # driver-7: no vehicle
    assert _rows(korean)[0][:5] == ("번호", "운수사", "기사명", "휴대전화", "기본 호차")
