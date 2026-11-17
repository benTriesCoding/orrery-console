"""Operators over HTTP (Phase 6.1, requirements 7.2, FR-FLEET-07..09, NFR-SEC-05).

Permissions per role and operator isolation are in test_access_matrix.py; provider
behaviour in tests/contract/. Here: create, partial edit, the licence upload and
download (type, size, random names, replacement), audit entries, masking and export.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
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
from app.store.files import MAX_UPLOAD_BYTES
from app.store.models import AuditLogRow
from tests.factories import api_login

OPERATORS = f"{API_V1_PREFIX}/operators"
PDF = b"%PDF-1.4\n% test licence (fictional)\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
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

    async def upload(
        self, operator_id: str, content: bytes, name: str = "licence.pdf"
    ) -> httpx.Response:
        return await self.http.put(
            f"{OPERATORS}/{operator_id}/license",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            files={"file": (name, content, "application/octet-stream")},
        )


def new_operator(**changes: Any) -> dict[str, Any]:
    return {
        "name": "Saebit Mobility",
        "address": "7 Test-ro, Yuseong-gu, Daejeon (fictional)",
        "phone": "042-000-0007",
        "business_reg_no": "000-00-00007",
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


async def _audit(entity_id: str) -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity_id == entity_id)
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


def _rows(response: httpx.Response) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


def _stored_files() -> list[Path]:
    folder = get_settings().upload_dir
    return sorted(folder.iterdir()) if folder.exists() else []


async def test_create_and_edit_are_stored_masked_and_audited(api: Api) -> None:
    await api.login("admin")

    created = await api.send("POST", OPERATORS, new_operator())
    operator = created.json()
    edited = await api.send("PATCH", f"{OPERATORS}/{operator['id']}", {"address": "8 Test-ro"})
    unchanged = await api.send("PATCH", f"{OPERATORS}/{operator['id']}", {"address": "8 Test-ro"})
    await api.login("region")
    read = await api.get(f"{OPERATORS}/{operator['id']}")
    entries = await _audit(operator["id"])

    assert created.status_code == 201, created.text
    assert (operator["name"], operator["is_active"], operator["license_file_url"]) == (
        "Saebit Mobility",
        True,
        None,
    )
    assert operator["phone"] == "042-000-0007"  # the admin may see contact data
    assert edited.status_code == 200 and edited.json()["address"] == "8 Test-ro"
    assert edited.json()["business_reg_no"] == "000-00-00007"  # fields not sent stay
    assert unchanged.status_code == 200
    assert read.json()["phone"] == "042-***-0007"  # masked without pii.reveal
    assert [entry.action for entry in entries] == ["create", "update"]  # no entry for no change
    assert entries[0].after is not None and entries[0].after["phone"] == "[redacted]"
    assert entries[1].after == {"address": "8 Test-ro"}


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        (new_operator(name="Hanbit Transit"), "name", "name_taken"),
        (new_operator(phone="call me"), "phone", "string_pattern_mismatch"),
        (new_operator(name=""), "name", "string_too_short"),
        ({"name": "Only a name"}, "address", "missing"),
    ],
)
async def test_invalid_operators_get_field_errors(
    api: Api, body: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")

    response = await api.send("POST", OPERATORS, body)

    assert response.status_code == 422, response.text
    assert (response.json()["errors"][0]["field"], response.json()["errors"][0]["code"]) == (
        field,
        code,
    )


async def test_an_operator_account_edits_its_own_operator_but_adds_none(api: Api) -> None:
    await api.login("operator")

    added = await api.send("POST", OPERATORS, new_operator())
    edited = await api.send("PATCH", f"{OPERATORS}/{api.hanbit}", {"name": "Hanbit Transit Co."})

    assert added.status_code == 403
    assert edited.status_code == 200 and edited.json()["name"] == "Hanbit Transit Co."
    assert edited.json()["phone"] == "042-***-0000"  # their own phone, still masked


async def test_a_licence_is_uploaded_renamed_downloaded_and_replaced(api: Api) -> None:
    await api.login("admin")

    first = await api.upload(api.hanbit, PDF, "Hanbit licence.pdf")
    first_files = _stored_files()
    download = await api.get(f"{OPERATORS}/{api.hanbit}/license")
    second = await api.upload(api.hanbit, PNG, "scan.png")
    second_files = _stored_files()
    image = await api.get(f"{OPERATORS}/{api.hanbit}/license")
    entries = await _audit(api.hanbit)

    assert first.status_code == 200, first.text
    reference = first.json()["license_file_url"]
    assert reference.startswith("local:") and reference.endswith(".pdf")
    assert [path.name for path in first_files] == [reference.removeprefix("local:")]
    assert "Hanbit" not in reference  # stored under a random name (NFR-SEC-05)
    assert download.status_code == 200 and download.content == PDF
    assert download.headers["content-type"] == "application/pdf"
    disposition = download.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="license_Hanbit_Transit.pdf"')
    assert second.json()["license_file_url"].endswith(".png")
    assert len(second_files) == 1 and second_files[0].suffix == ".png"  # the old file is gone
    assert image.content == PNG and image.headers["content-type"] == "image/png"
    assert [entry.action for entry in entries] == ["update", "update"]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "file_type"),
        (b"MZ\x90\x00 not a document", "file_type"),
        (b"", "file_type"),
        (b"%PDF-" + b"0" * MAX_UPLOAD_BYTES, "file_too_large"),
    ],
    # Short test names: by default pytest puts the file content into the test's name, and
    # the 5 MB one is longer than Windows allows in an environment variable.
    ids=["svg", "program", "empty", "too_large"],
)
async def test_other_files_are_refused(api: Api, content: bytes, code: str) -> None:
    await api.login("admin")

    response = await api.upload(api.hanbit, content, "licence.pdf")  # the name does not count

    assert response.status_code == 422
    assert (response.json()["errors"][0]["field"], response.json()["errors"][0]["code"]) == (
        "file",
        code,
    )
    assert _stored_files() == []


async def test_no_licence_yet_is_not_found(api: Api) -> None:
    await api.login("region")

    response = await api.get(f"{OPERATORS}/{api.hanbit}/license")

    assert response.status_code == 404


async def test_export_has_localized_headers_and_masked_phones(api: Api) -> None:
    await api.login("admin")
    await api.upload(api.hanbit, PDF)
    await api.login("region")

    english = await api.http.get(
        f"{OPERATORS}/export", params={"region_id": api.region}, headers={"Accept-Language": "en"}
    )
    korean = await api.http.get(
        f"{OPERATORS}/export", params={"region_id": api.region}, headers={"Accept-Language": "ko"}
    )

    assert english.status_code == 200, english.text
    assert 'filename="operators_DJ_' in english.headers["content-disposition"]
    rows = _rows(english)
    assert rows[0] == (
        "No.",
        "Name",
        "Address",
        "Phone",
        "Business registration no.",
        "License",
        "Registered",
    )
    assert rows[1][:6] == (
        1,
        "Hanbit Transit",
        "1 Demo-ro, Yuseong-gu, Daejeon (fictional)",
        "042-***-0000",
        "000-00-00001",
        "Attached",
    )
    ko_rows = _rows(korean)
    assert ko_rows[0][:6] == ("번호", "운수사명", "주소", "전화번호", "사업자등록번호", "면허증")
    assert ko_rows[1][5] == "첨부됨"
