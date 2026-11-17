"""Notices over HTTP (Phase 10.1, FR-APP-03) and the demo content seed.

Permissions per role are in test_access_matrix.py; the HTML cleaner in test_richtext.py.
Here: the list with its filters, search, sort and order; registering (cleaned body, who
registered, OFF by default); field errors; editing (only what is sent, checked like a new
notice, a pure status change audited as such, an unchanged save not audited); deleting;
items of another region or kind looking missing; and the seed not bringing back a demo
notice deleted in the console.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker, new_id
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.schemas.content import BODY_TEXT_MAX
from app.seed import read_content_seed, seed_accounts, seed_content
from app.store.models import AuditLogRow, ContentItemRow
from tests.factories import api_login

NOTICES = f"{API_V1_PREFIX}/content/notices"
MONDAY_9AM = datetime(2026, 10, 5, 0, 0, tzinfo=UTC)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    ids: dict[str, str]  # title -> notice ID
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def send(self, method: str, path: str, body: Any = None) -> httpx.Response:
        return await self.http.request(
            method,
            path,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )


def _row(region_id: str, title: str, locale: str, status: str, hours: int, kind: str = "notice"):
    when = MONDAY_9AM + timedelta(hours=hours)
    return ContentItemRow(
        id=new_id(),
        region_id=region_id,
        kind=kind,
        locale=locale,
        title=title,
        body="<p>Invented test text.</p>",
        status=status,
        created_at=when,
        updated_at=when,
    )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        rows = [
            _row(dj, "Holiday hours", "en", "on", 0),
            _row(dj, "운행 시간 안내", "ko", "on", 1),
            _row(dj, "Draft update", "en", "off", 2),
            _row("another-region", "Other region", "en", "on", 3),
            _row(dj, "A question", "en", "on", 4, kind="faq"),
        ]
        session.add_all(rows)
        await session.commit()
        ids = {row.title: row.id for row in rows}
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, ids)
    await dispose_engine()


def titles(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


async def audit_entries(entity_id: str) -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(
            select(AuditLogRow).where(AuditLogRow.entity_id == entity_id).order_by(AuditLogRow.ts)
        )
        return list(rows)


# ---------------------------------------------------------------- list


async def test_list_filters_searches_and_sorts(api: Api) -> None:
    await api.login("region")

    every = await api.get(NOTICES)
    english = await api.get(NOTICES, locale="en")
    on = await api.get(NOTICES, status="on")
    found = await api.get(NOTICES, q="HOURS", q_field="title")
    by_title = await api.get(NOTICES, sort="title:asc")
    paged = await api.get(NOTICES, page=2, page_size=10)

    # Newest first; the FAQ item and the other region's notice are not notices of DJ.
    assert titles(every) == ["Draft update", "운행 시간 안내", "Holiday hours"]
    assert every.json()["total"] == 3
    assert titles(english) == ["Draft update", "Holiday hours"]
    assert titles(on) == ["운행 시간 안내", "Holiday hours"]
    assert titles(found) == ["Holiday hours"]
    assert titles(by_title) == ["Draft update", "Holiday hours", "운행 시간 안내"]
    assert (titles(paged), paged.json()["total"]) == ([], 3)


async def test_list_rejects_an_unknown_language_or_sort(api: Api) -> None:
    await api.login("admin")

    language = await api.get(NOTICES, locale="fr")
    sort = await api.get(NOTICES, sort="status:asc")

    assert (language.status_code, language.json()["errors"][0]["code"]) == (422, "enum")
    assert (sort.status_code, sort.json()["errors"][0]["code"]) == (422, "invalid_sort")


async def test_items_of_another_region_or_kind_look_missing(api: Api) -> None:
    await api.login("admin")

    for title in ("Other region", "A question"):
        notice_id = api.ids[title]
        read = await api.get(f"{NOTICES}/{notice_id}")
        edit = await api.send("PATCH", f"{NOTICES}/{notice_id}", {"title": "x"})
        delete = await api.send("DELETE", f"{NOTICES}/{notice_id}")

        assert (read.status_code, edit.status_code, delete.status_code) == (404, 404, 404)
        assert read.json()["type"] == "urn:orrery:problem:not-found"


# ---------------------------------------------------------------- create


async def test_register_cleans_the_body_and_records_who(api: Api) -> None:
    await api.login("admin")

    response = await api.send(
        "POST",
        NOTICES,
        {
            "locale": "ko",
            "title": "  새 공지  ",
            "body": '<p onclick="x()">안녕<script>alert(1)</script></p><img src=x>',
        },
    )

    assert response.status_code == 201, response.text
    notice = response.json()
    assert notice["title"] == "새 공지"
    assert notice["body"] == "<p>안녕</p>"
    assert (notice["kind"], notice["status"], notice["region_id"]) == ("notice", "off", api.region)
    assert notice["created_by_name"] == notice["updated_by_name"] is not None
    shown = await api.get(f"{NOTICES}/{notice['id']}")
    assert shown.json() == notice

    (entry,) = await audit_entries(notice["id"])
    assert (entry.action, entry.entity, entry.region_id) == ("create", "content_item", api.region)
    assert entry.after is not None
    assert entry.after["title"] == "새 공지"
    assert entry.after["body"] == "[redacted]"  # the text never reaches the audit log


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"body": "<p></p><p>&nbsp;</p>"}, "body", "missing"),
        ({"body": "<script>only a script</script>"}, "body", "missing"),
        ({"body": f"<p>{'a' * (BODY_TEXT_MAX + 1)}</p>"}, "body", "string_too_long"),
        ({"title": ""}, "title", "string_too_short"),
        ({"title": "t" * 201}, "title", "string_too_long"),
        ({"locale": "fr"}, "locale", "enum"),
        ({"locale": "not a language"}, "locale", "string_pattern_mismatch"),
        ({"status": "maybe"}, "status", "enum"),
        ({"pinned": True}, "pinned", "extra_forbidden"),
    ],
)
async def test_invalid_notices_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")
    body = {"locale": "en", "title": "Title", "body": "<p>Text</p>", **changes}

    response = await api.send("POST", NOTICES, body)

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors
    assert "only a script" not in response.text  # submitted values are never echoed


async def test_text_length_counts_text_not_markup(api: Api) -> None:
    await api.login("admin")
    text = "a" * BODY_TEXT_MAX

    response = await api.send(
        "POST",
        NOTICES,
        {"locale": "en", "title": "Long", "body": f"<p><strong>{text}</strong></p>"},
    )

    assert response.status_code == 201, response.text


# ---------------------------------------------------------------- edit and delete


async def test_patch_changes_only_what_is_sent_and_is_checked_like_a_new_notice(
    api: Api,
) -> None:
    await api.login("admin")
    path = f"{NOTICES}/{api.ids['Holiday hours']}"

    renamed = await api.send("PATCH", path, {"title": "Holiday hours (new)"})
    emptied = await api.send("PATCH", path, {"body": "<p> </p>"})
    french = await api.send("PATCH", path, {"locale": "fr"})

    assert renamed.status_code == 200, renamed.text
    notice = renamed.json()
    assert (notice["title"], notice["locale"], notice["status"]) == (
        "Holiday hours (new)",
        "en",
        "on",
    )
    assert notice["body"] == "<p>Invented test text.</p>"
    assert notice["created_by_name"] is None  # registered by nobody (test data)
    assert notice["updated_by_name"] is not None
    assert (emptied.status_code, emptied.json()["errors"][0]["field"]) == (422, "body")
    assert (french.status_code, french.json()["errors"][0]["code"]) == (422, "enum")


async def test_status_changes_are_audited_as_such_and_unchanged_saves_not_at_all(
    api: Api,
) -> None:
    await api.login("admin")
    notice_id = api.ids["Draft update"]
    path = f"{NOTICES}/{notice_id}"

    switched = await api.send("PATCH", path, {"status": "on"})
    same = await api.send("PATCH", path, {"status": "on", "title": "Draft update"})
    edited = await api.send("PATCH", path, {"body": "<p>New text</p>"})

    assert switched.json()["status"] == "on"
    assert same.status_code == edited.status_code == 200
    first, second = await audit_entries(notice_id)
    assert (first.action, first.before, first.after) == (
        "status_change",
        {"status": "off"},
        {"status": "on"},
    )
    assert (second.action, second.after) == ("update", {"body": "[redacted]"})


async def test_delete_removes_the_notice_and_keeps_an_audit_entry(api: Api) -> None:
    await api.login("admin")
    notice_id = api.ids["Holiday hours"]

    deleted = await api.send("DELETE", f"{NOTICES}/{notice_id}")
    again = await api.send("DELETE", f"{NOTICES}/{notice_id}")

    assert (deleted.status_code, deleted.content) == (204, b"")
    assert again.status_code == 404
    assert (await api.get(f"{NOTICES}/{notice_id}")).status_code == 404
    (entry,) = await audit_entries(notice_id)
    assert entry.action == "delete"
    assert entry.before is not None and entry.before["title"] == "Holiday hours"


# ---------------------------------------------------------------- demo seed


async def test_demo_notices_are_seeded_once_and_stay_deleted(api: Api) -> None:
    folder = get_settings().seed_dir / "daejeon-demo"
    items = read_content_seed(folder)
    assert {item.values["locale"] for item in items} == {"en", "ko"}

    async with get_sessionmaker()() as session:
        first = await seed_content(session, folder, "DJ")
        await session.commit()
    async with get_sessionmaker()() as session:
        second = await seed_content(session, folder, "DJ")
        await session.commit()
    assert (first, second) == ((len(items), 0), (0, len(items)))

    await api.login("admin")
    seeded = (await api.get(NOTICES, q=items[0].values["title"])).json()["items"][0]
    assert seeded["external_ref"] == f"seed:{items[0].key}"
    assert (await api.send("DELETE", f"{NOTICES}/{seeded['id']}")).status_code == 204
    async with get_sessionmaker()() as session:
        third = await seed_content(session, folder, "DJ")
        await session.commit()
    assert third == (0, len(items))  # the deleted one is not brought back
    assert (await api.get(NOTICES, q=items[0].values["title"])).json()["total"] == 0
