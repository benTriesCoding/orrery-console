"""Vehicles and operators over HTTP (Phase 5.3, requirements 7.2, FR-FLEET-01..05).

Permissions per role and operator isolation are in test_access_matrix.py; provider
behaviour in tests/contract/. Here: list parameters, validation messages (codes the UI
translates), partial updates, status changes, audit entries, export and masking.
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
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

VEHICLES = f"{API_V1_PREFIX}/vehicles"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    operator: str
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

    def new_vehicle(self, **changes: Any) -> dict[str, Any]:
        return {
            "operator_id": self.operator,
            "display_name": "DJ07",
            "plate_number": "00바1007",
            "model": "MB-15 Electric (fictional)",
            "model_year": 2025,
            "capacity": 15,
            "wheelchair_spaces": 1,
            "fuel_type": "electric",
            "fuel_efficiency": 1.3,
            "fuel_efficiency_unit": "km_per_kwh",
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
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, hanbit)
    await dispose_engine()


def sheet_rows(content: bytes) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


def names(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [vehicle["display_name"] for vehicle in response.json()["items"]]


async def _audit(entity_id: str) -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity_id == entity_id)
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def test_list_sorts_filters_and_searches(api: Api) -> None:
    await api.login("region")

    first = await api.get(VEHICLES)
    assert first.json()["total"] == 7
    assert names(first) == ["DJ-T", "DJ01", "DJ02", "DJ03", "DJ04", "DJ05", "DJ06"]
    assert names(await api.get(VEHICLES, sort="capacity:asc"))[0] == "DJ06"  # the 9-seater
    assert names(await api.get(VEHICLES, q="1003", q_field="plate_number")) == ["DJ03"]
    assert names(await api.get(VEHICLES, q="dj0")) == [f"DJ0{i}" for i in range(1, 7)]
    assert len(names(await api.get(VEHICLES, operator_id=api.operator))) == 7
    assert names(await api.get(VEHICLES, status="maintenance")) == []
    bad = await api.get(VEHICLES, sort="model:asc")
    assert (bad.status_code, bad.json()["errors"][0]["code"]) == (422, "invalid_sort")


async def test_create_edit_and_status_change_are_stored_and_audited(api: Api) -> None:
    await api.login("operator")

    created = await api.send("POST", VEHICLES, api.new_vehicle())
    vehicle = created.json()
    edited = await api.send("PATCH", f"{VEHICLES}/{vehicle['id']}", {"capacity": 12})
    stopped = await api.send(
        "POST", f"{VEHICLES}/{vehicle['id']}/status", {"status": "maintenance"}
    )
    snapshot = await api.get(f"{API_V1_PREFIX}/live/snapshot")
    read = await api.get(f"{VEHICLES}/{vehicle['id']}")
    entries = await _audit(vehicle["id"])

    assert created.status_code == 201, created.text
    assert (vehicle["status"], vehicle["display_name"]) == ("active", "DJ07")
    assert edited.status_code == 200 and edited.json()["capacity"] == 12
    assert edited.json()["plate_number"] == "00바1007"  # fields not sent keep their value
    assert stopped.status_code == 200 and stopped.json()["status"] == "maintenance"
    assert read.json()["status"] == "maintenance" and read.json()["capacity"] == 12
    # FR-FLEET-04: a vehicle that is not active is not on the live map.
    assert vehicle["id"] not in {item["id"] for item in snapshot.json()["vehicles"]}
    assert [entry.action for entry in entries] == ["create", "update", "status_change"]
    assert entries[0].after is not None and entries[0].after["plate_number"] == "00바1007"
    assert (entries[1].before, entries[1].after) == ({"capacity": 15}, {"capacity": 12})
    assert entries[2].after == {"status": "maintenance"}


async def test_a_patch_that_changes_nothing_is_not_audited(api: Api) -> None:
    await api.login("admin")
    vehicle = (await api.get(VEHICLES, q="DJ01")).json()["items"][0]

    response = await api.send("PATCH", f"{VEHICLES}/{vehicle['id']}", {"capacity": 15})

    assert response.status_code == 200
    assert await _audit(vehicle["id"]) == []


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"plate_number": "AB-1234"}, "plate_number", "plate_pattern"),
        ({"plate_number": "00바1001"}, "plate_number", "plate_taken"),
        ({"display_name": "DJ01"}, "display_name", "name_taken"),
        ({"operator_id": "no-such-operator"}, "operator_id", "unknown_operator"),
        ({"capacity": 0}, "capacity", "greater_than_equal"),
        ({"capacity": 61}, "capacity", "less_than_equal"),
        ({"model_year": 1989}, "model_year", "greater_than_equal"),
        ({"model_year": datetime.now(UTC).year + 2}, "model_year", "model_year_max"),
        ({"fuel_efficiency": 0}, "fuel_efficiency", "greater_than"),
        ({"fuel_type": "steam"}, "fuel_type", "enum"),
        ({"colour": "red"}, "colour", "extra_forbidden"),
    ],
)
async def test_invalid_vehicles_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.send("POST", VEHICLES, api.new_vehicle(**changes))

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors
    assert "AB-1234" not in response.text and "steam" not in response.text  # no echo


async def test_patch_is_checked_like_a_new_vehicle(api: Api) -> None:
    await api.login("admin")
    vehicle = (await api.get(VEHICLES, q="DJ02")).json()["items"][0]

    too_big = await api.send("PATCH", f"{VEHICLES}/{vehicle['id']}", {"capacity": 99})
    taken = await api.send("PATCH", f"{VEHICLES}/{vehicle['id']}", {"plate_number": "00바1003"})
    future = datetime.now(UTC).year + 2
    year = await api.send("PATCH", f"{VEHICLES}/{vehicle['id']}", {"model_year": future})

    assert too_big.json()["errors"][0] == {
        "field": "capacity",
        "message": "Input should be less than or equal to 60",
        "code": "less_than_equal",
        "params": {"le": 60},
    }
    assert taken.json()["errors"][0]["code"] == "plate_taken"
    assert year.json()["errors"][0]["params"] == {"max": datetime.now(UTC).year + 1}


async def test_export_has_localized_headers_and_the_filtered_rows(api: Api) -> None:
    await api.login("region")

    english = await api.get(f"{VEHICLES}/export", sort="display_name:desc")
    korean = await api.http.get(
        f"{VEHICLES}/export",
        params={"region_id": api.region, "q": "DJ0"},
        headers={"Accept-Language": "ko-KR,ko;q=0.9"},
    )

    assert english.status_code == 200
    assert english.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    disposition = english.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="vehicles_DJ_')
    rows = sheet_rows(english.content)
    assert rows[0][:4] == ("No.", "Name", "Operator", "Plate number")
    assert rows[1][:3] == (1, "DJ06", "Hanbit Transit")
    assert rows[1][8:12] == ("Hybrid", 11.5, "km/L", "Active")
    assert isinstance(rows[1][12], datetime)  # a real Excel date, in Seoul time
    assert len(rows) == 8
    ko_rows = sheet_rows(korean.content)
    assert ko_rows[0][:4] == ("번호", "호차", "운수사", "차량 번호")
    assert ko_rows[1][8] == "전기" and len(ko_rows) == 7  # DJ-T is not "DJ0..."


async def test_operator_phones_are_masked_without_pii_reveal(api: Api) -> None:
    await api.login("region")
    masked = (await api.get(f"{API_V1_PREFIX}/operators")).json()["items"][0]
    await api.login("admin")
    full = (await api.get(f"{API_V1_PREFIX}/operators")).json()["items"][0]

    assert (masked["name"], masked["phone"]) == ("Hanbit Transit", "042-***-0000")
    assert full["phone"] == "042-000-0000"
