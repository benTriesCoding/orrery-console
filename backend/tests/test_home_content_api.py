"""Home content over HTTP (Phase 10.2, FR-APP-01, FR-LIST-09): top banners and spot bubbles.

Permissions per role are in test_access_matrix.py; the shared list, edit and delete rules
in test_notices_api.py. Here: the rider app's order and moving items within a language;
the publish window and link checks; images (types, size, replacing, removing, showing);
a banner needing its image to be ON; and Publish (what reaches the provider, the record,
and "changed since").
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.refs import region_id_by_code
from app.schemas.enums import ContentKind
from app.seed import read_content_seed, seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

BANNERS = f"{API_V1_PREFIX}/content/banners"
BUBBLES = f"{API_V1_PREFIX}/content/spot-bubbles"
SEED = Path(__file__).resolve().parents[2] / "seed" / "daejeon-demo"
PNG = (SEED / "images" / "banner-service.png").read_bytes()
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"\x00" * 64


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    csrf: str = ""

    async def login(self, role: str = "admin") -> None:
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

    async def upload(self, path: str, content: bytes, name: str = "a.png") -> httpx.Response:
        return await self.http.put(
            path,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            files={"file": (name, content, "application/octet-stream")},
        )

    async def new(self, path: str, title: str, locale: str = "en", **extra: Any) -> str:
        response = await self.send("POST", path, {"locale": locale, "title": title, **extra})
        assert response.status_code == 201, response.text
        return str(response.json()["id"])


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj)
    await dispose_engine()


def titles(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


def codes(response: httpx.Response) -> set[tuple[str, str]]:
    assert response.status_code == 422, response.text
    return {(error["field"], error["code"]) for error in response.json()["errors"]}


def uploads() -> set[str]:
    folder = get_settings().upload_dir
    return {path.name for path in folder.iterdir()} if folder.is_dir() else set()


# ---------------------------------------------------------------- order


async def test_new_items_go_last_and_move_within_their_language(api: Api) -> None:
    await api.login()
    a = await api.new(BANNERS, "A")
    await api.new(BANNERS, "가", locale="ko")
    b = await api.new(BANNERS, "B")
    c = await api.new(BANNERS, "C")

    assert titles(await api.get(BANNERS)) == ["A", "가", "B", "C"]
    up = await api.send("POST", f"{BANNERS}/{b}/move", {"direction": "up"})
    assert up.status_code == 200, up.text
    # B passes A (the Korean item between them does not count) and keeps its place
    assert titles(await api.get(BANNERS, locale="en")) == ["B", "A", "C"]
    assert titles(await api.get(BANNERS, locale="ko")) == ["가"]
    await api.send("POST", f"{BANNERS}/{a}/move", {"direction": "down"})
    assert titles(await api.get(BANNERS, locale="en")) == ["B", "C", "A"]

    first = await api.send("POST", f"{BANNERS}/{b}/move", {"direction": "up"})
    last = await api.send("POST", f"{BANNERS}/{a}/move", {"direction": "down"})
    assert first.status_code == last.status_code == 200  # nothing to pass: unchanged
    assert titles(await api.get(BANNERS, locale="en")) == ["B", "C", "A"]
    assert titles(await api.get(BANNERS, sort="title:desc")) == ["가", "C", "B", "A"]
    bad = await api.send("POST", f"{BANNERS}/{c}/move", {"direction": "left"})
    assert ("direction", "literal_error") in codes(bad)


async def test_a_move_is_audited_only_when_something_moved(api: Api) -> None:
    await api.login()
    a = await api.new(BANNERS, "A")
    b = await api.new(BANNERS, "B")

    await api.send("POST", f"{BANNERS}/{a}/move", {"direction": "up"})  # already first
    await api.send("POST", f"{BANNERS}/{b}/move", {"direction": "up"})

    async with get_sessionmaker()() as session:
        entries = (
            await session.scalars(
                select(AuditLogRow).where(
                    AuditLogRow.entity == "content_item", AuditLogRow.action == "update"
                )
            )
        ).all()
    assert [(entry.entity_id, entry.before, entry.after) for entry in entries] == [
        (b, {"sort_order": 2}, {"sort_order": 1})
    ]


# ---------------------------------------------------------------- fields


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"link_url": "javascript:alert(1)"}, "link_url", "link_url"),
        ({"link_url": "www.example.com"}, "link_url", "link_url"),
        ({"link_url": "https://" + "a" * 500}, "link_url", "string_too_long"),
        (
            {"publish_from": "2026-11-02T00:00:00Z", "publish_to": "2026-11-01T00:00:00Z"},
            "publish_to",
            "window_order",
        ),
        ({"publish_from": "2026-11-02T00:00:00"}, "publish_from", "timezone_aware"),
        ({"locale": "fr"}, "locale", "enum"),
        ({"status": "on"}, "status", "image_required"),  # a banner needs its image to be ON
        ({"body": "<p>x</p>"}, "body", "extra_forbidden"),
    ],
)
async def test_invalid_banners_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login()

    response = await api.send("POST", BANNERS, {"locale": "en", "title": "T", **changes})

    assert (field, code) in codes(response)
    assert "javascript" not in response.text


async def test_window_and_link_are_stored_and_can_be_cleared(api: Api) -> None:
    await api.login()
    window = {
        "publish_from": "2026-11-01T09:00:00+09:00",
        "publish_to": "2026-11-30T23:59:00+09:00",
        "link_url": "https://example.com/promo",
    }
    item_id = await api.new(BUBBLES, "Promo", **window)

    stored = (await api.get(f"{BUBBLES}/{item_id}")).json()
    cleared = await api.send("PATCH", f"{BUBBLES}/{item_id}", {"publish_to": None, "link_url": ""})
    reversed_window = await api.send(
        "PATCH", f"{BUBBLES}/{item_id}", {"publish_to": "2026-10-01T00:00:00Z"}
    )

    assert (stored["publish_from"], stored["publish_to"]) == (
        "2026-11-01T00:00:00Z",
        "2026-11-30T14:59:00Z",
    )
    assert stored["link_url"] == "https://example.com/promo"
    assert (cleared.json()["publish_to"], cleared.json()["link_url"]) == (None, None)
    assert ("publish_to", "window_order") in codes(reversed_window)


async def test_spot_bubbles_need_no_image_to_be_on(api: Api) -> None:
    await api.login()

    response = await api.send("POST", BUBBLES, {"locale": "ko", "title": "말풍선", "status": "on"})

    assert response.status_code == 201, response.text
    assert (response.json()["kind"], response.json()["status"]) == ("spot_bubble", "on")


# ---------------------------------------------------------------- images


async def test_images_are_checked_shown_replaced_and_removed(api: Api) -> None:
    await api.login()
    item_id = await api.new(BANNERS, "With image")
    path = f"{BANNERS}/{item_id}/image"
    before = uploads()

    assert (await api.get(path)).status_code == 404  # no image yet
    assert ("file", "image_type") in codes(await api.upload(path, GIF, "a.gif"))
    assert ("file", "image_type") in codes(await api.upload(path, PDF, "a.png"))
    too_big = await api.upload(path, b"\x89PNG\r\n\x1a\n" + b"\x00" * (2 * 1024 * 1024))
    assert codes(too_big) == {("file", "file_too_large")}
    assert too_big.json()["errors"][0]["params"] == {"max_mb": 2}
    assert uploads() == before  # nothing kept from the refused files

    first = await api.upload(path, PNG)
    assert first.status_code == 200, first.text
    assert first.json()["image_url"].startswith("local:")
    shown = await api.get(path)
    assert (shown.status_code, shown.content) == (200, PNG)
    assert shown.headers["content-type"] == "image/png"
    assert shown.headers["x-content-type-options"] == "nosniff"
    assert shown.headers["content-disposition"].startswith("inline")

    on = await api.send("PATCH", f"{BANNERS}/{item_id}", {"status": "on"})
    assert on.json()["status"] == "on"
    replaced = await api.upload(path, JPEG, "b.jpg")
    assert (await api.get(path)).headers["content-type"] == "image/jpeg"
    assert len(uploads() - before) == 1  # the replaced file is gone

    refused = await api.send("DELETE", path)
    assert codes(refused) == {("file", "image_required")}  # ON banners keep their image
    await api.send("PATCH", f"{BANNERS}/{item_id}", {"status": "off"})
    removed = await api.send("DELETE", path)
    assert (removed.status_code, removed.json()["image_url"]) == (200, None)
    assert (await api.get(path)).status_code == 404
    assert uploads() == before
    assert replaced.json()["image_url"] != first.json()["image_url"]


async def test_deleting_an_item_deletes_its_image(api: Api) -> None:
    await api.login()
    item_id = await api.new(BUBBLES, "Bubble")
    before = uploads()
    await api.upload(f"{BUBBLES}/{item_id}/image", PNG)
    assert len(uploads() - before) == 1

    deleted = await api.send("DELETE", f"{BUBBLES}/{item_id}")

    assert deleted.status_code == 204
    assert uploads() == before


async def test_an_image_of_another_kind_or_region_looks_missing(api: Api) -> None:
    await api.login()
    banner = await api.new(BANNERS, "Banner")
    await api.upload(f"{BANNERS}/{banner}/image", PNG)

    as_bubble = await api.get(f"{BUBBLES}/{banner}/image")
    elsewhere = await api.http.get(
        f"{BANNERS}/{banner}/image", params={"region_id": "no-such-region"}
    )

    assert as_bubble.status_code == elsewhere.status_code == 404


# ---------------------------------------------------------------- publish


async def test_publish_sends_the_on_items_in_order_and_records_it(api: Api) -> None:
    await api.login()
    provider = get_provider()  # the mock (wrapped for timing; attributes pass through)
    shown = await api.new(BUBBLES, "Shown", status="on")
    await api.new(BUBBLES, "Hidden")
    second = await api.new(BUBBLES, "보임", locale="ko", status="on")
    state = f"{BUBBLES}/publication"

    before = (await api.get(state)).json()
    published = await api.send("POST", f"{BUBBLES}/publish")
    after = (await api.get(state)).json()

    assert before == {"last": None, "changed": True, "item_count": 2}
    assert published.status_code == 200, published.text
    record = published.json()
    assert (record["kind"], record["item_count"]) == ("spot_bubble", 2)
    assert record["published_by_name"] is not None
    sent = provider.published[(api.region, ContentKind.SPOT_BUBBLE)]
    assert [item.id for item in sent] == [shown, second]
    assert after == {"last": record, "changed": False, "item_count": 2}
    # Banners have their own list and record.
    assert (await api.get(f"{BANNERS}/publication")).json()["last"] is None

    # Changing an OFF item changes nothing the rider app sees ...
    hidden = (await api.get(BUBBLES, q="Hidden")).json()["items"][0]["id"]
    await api.send("PATCH", f"{BUBBLES}/{hidden}", {"title": "Still hidden"})
    assert (await api.get(state)).json()["changed"] is False
    # ... but the order of ON items, their text or a new ON item does.
    await api.send("PATCH", f"{BUBBLES}/{shown}", {"title": "Shown, renamed"})
    assert (await api.get(state)).json()["changed"] is True

    async with get_sessionmaker()() as session:
        entry = await session.scalar(select(AuditLogRow).where(AuditLogRow.action == "publish"))
    assert entry is not None
    assert (entry.entity, entry.after) == (
        "content_publication",
        {"kind": "spot_bubble", "item_count": 2},
    )


async def test_publishing_nothing_empties_the_rider_apps_list(api: Api) -> None:
    await api.login()
    provider = get_provider()  # the mock (wrapped for timing; attributes pass through)

    response = await api.send("POST", f"{BANNERS}/publish")

    assert (response.status_code, response.json()["item_count"]) == (200, 0)
    assert provider.published[(api.region, ContentKind.BANNER)] == []


# ---------------------------------------------------------------- seed


def test_demo_home_content_has_images_for_every_banner_that_is_on() -> None:
    items = read_content_seed(SEED)
    banners = [item for item in items if item.kind == ContentKind.BANNER]
    bubbles = [item for item in items if item.kind == ContentKind.SPOT_BUBBLE]

    assert banners and bubbles
    assert all(item.image for item in banners if item.values["status"] == "on")
    assert {item.values["locale"] for item in banners + bubbles} == {"en", "ko"}
