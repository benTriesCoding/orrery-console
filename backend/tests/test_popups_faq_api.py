"""Popups and FAQ over HTTP (Phase 10.3, FR-APP-02, FR-APP-05).

Permissions per role are in test_access_matrix.py; what popups share with banners (images,
order, window, Publish) in test_home_content_api.py, and what FAQ shares with notices in
test_notices_api.py. Here: a popup's type (an image popup needs its image to be ON, a text
popup needs a body, an image popup has none), and FAQ categories (filter, sort, list).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.refs import region_id_by_code
from app.schemas.enums import ContentKind
from app.seed import seed_accounts
from tests.factories import api_login

POPUPS = f"{API_V1_PREFIX}/content/popups"
FAQ = f"{API_V1_PREFIX}/content/faq"
PNG = (
    Path(__file__).resolve().parents[2] / "seed" / "daejeon-demo" / "images" / "banner-app.png"
).read_bytes()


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

    async def new(self, path: str, **body: Any) -> dict[str, Any]:
        response = await self.send("POST", path, body)
        assert response.status_code == 201, response.text
        return dict(response.json())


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
            api = Api(http, dj)
            await api.login()
            yield api
    await dispose_engine()


def codes(response: httpx.Response) -> set[tuple[str, str]]:
    assert response.status_code == 422, response.text
    return {(error["field"], error["code"]) for error in response.json()["errors"]}


def titles(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


# ---------------------------------------------------------------- popups


async def test_a_text_popup_needs_a_body_and_an_image_popup_has_none(api: Api) -> None:
    text = await api.new(
        POPUPS,
        locale="en",
        title="Holiday hours",
        popup_type="text",
        body='<p onclick="x()">Open <strong>08:00</strong></p><script>alert(1)</script>',
        status="on",  # a text popup needs no image
    )
    image = await api.new(
        POPUPS, locale="en", title="Try the app", popup_type="image", body="<p>dropped</p>"
    )
    no_body = await api.send("POST", POPUPS, {"locale": "en", "title": "T", "popup_type": "text"})
    bad_type = await api.send("POST", POPUPS, {"locale": "en", "title": "T", "popup_type": "video"})

    assert (text["popup_type"], text["status"]) == ("text", "on")
    assert text["body"] == "<p>Open <strong>08:00</strong></p>"
    assert (image["popup_type"], image["body"]) == ("image", None)
    assert ("body", "missing") in codes(no_body)
    assert ("popup_type", "enum") in codes(bad_type)


async def test_an_image_popup_is_on_only_with_its_image(api: Api) -> None:
    popup = await api.new(POPUPS, locale="ko", title="앱 안내", popup_type="image")
    path = f"{POPUPS}/{popup['id']}"

    refused = await api.send("PATCH", path, {"status": "on"})
    uploaded = await api.http.put(
        f"{path}/image",
        params={"region_id": api.region},
        headers={CSRF_HEADER: api.csrf},
        files={"file": ("a.png", PNG, "image/png")},
    )
    on = await api.send("PATCH", path, {"status": "on"})
    keep_image = await api.send("DELETE", f"{path}/image")

    assert ("status", "image_required") in codes(refused)
    assert uploaded.status_code == 200, uploaded.text
    assert on.json()["status"] == "on"
    assert ("file", "image_required") in codes(keep_image)


async def test_switching_an_on_text_popup_to_an_image_one_needs_an_image(api: Api) -> None:
    popup = await api.new(
        POPUPS, locale="en", title="Notice", popup_type="text", body="<p>Hi</p>", status="on"
    )
    path = f"{POPUPS}/{popup['id']}"

    to_image = await api.send("PATCH", path, {"popup_type": "image"})
    off_and_image = await api.send("PATCH", path, {"popup_type": "image", "status": "off"})
    back_to_text = await api.send("PATCH", path, {"popup_type": "text"})

    assert ("status", "image_required") in codes(to_image)
    assert off_and_image.status_code == 200, off_and_image.text
    assert (off_and_image.json()["popup_type"], off_and_image.json()["body"]) == ("image", None)
    assert ("body", "missing") in codes(back_to_text)  # the body was dropped with the type


async def test_popups_are_ordered_and_published_like_home_content(api: Api) -> None:
    first = await api.new(
        POPUPS, locale="en", title="First", popup_type="text", body="<p>1</p>", status="on"
    )
    second = await api.new(
        POPUPS, locale="en", title="Second", popup_type="text", body="<p>2</p>", status="on"
    )
    await api.send("POST", f"{POPUPS}/{second['id']}/move", {"direction": "up"})

    published = await api.send("POST", f"{POPUPS}/publish")

    assert titles(await api.get(POPUPS)) == ["Second", "First"]
    assert published.json()["item_count"] == 2
    sent = get_provider().published[(api.region, ContentKind.POPUP)]
    assert [item.id for item in sent] == [second["id"], first["id"]]
    assert sent[0].body == "<p>2</p>"


# ---------------------------------------------------------------- FAQ


async def test_faq_items_have_a_category_to_filter_sort_and_list(api: Api) -> None:
    await api.new(FAQ, locale="en", category=" Booking ", title="How do I call?", body="<p>a</p>")
    await api.new(FAQ, locale="en", category="Service", title="When?", body="<p>b</p>")
    await api.new(FAQ, locale="ko", category="호출", title="호출 방법", body="<p>c</p>")
    await api.new(FAQ, locale="en", category="Booking", title="Book ahead?", body="<p>d</p>")

    booking = await api.get(FAQ, category="Booking")
    by_category = await api.get(FAQ, sort="category:asc,title:asc")
    every = await api.get(f"{FAQ}/categories")
    english = await api.get(f"{FAQ}/categories", locale="en")

    assert titles(booking) == ["Book ahead?", "How do I call?"]  # newest first
    assert booking.json()["items"][0]["category"] == "Booking"  # stored trimmed
    assert titles(by_category) == ["Book ahead?", "How do I call?", "When?", "호출 방법"]
    assert every.json() == ["Booking", "Service", "호출"]
    assert english.json() == ["Booking", "Service"]


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"category": ""}, "category", "string_too_short"),
        ({"category": "c" * 41}, "category", "string_too_long"),
        ({"body": "<p> </p>"}, "body", "missing"),
        ({"title": ""}, "title", "string_too_short"),
        ({"locale": "fr"}, "locale", "enum"),
    ],
)
async def test_invalid_faq_items_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    body = {"locale": "en", "category": "Booking", "title": "Q", "body": "<p>A</p>", **changes}

    assert (field, code) in codes(await api.send("POST", FAQ, body))


async def test_faq_edits_are_checked_like_new_items(api: Api) -> None:
    item = await api.new(FAQ, locale="en", category="Booking", title="Q", body="<p>A</p>")

    moved = await api.send("PATCH", f"{FAQ}/{item['id']}", {"category": "Service"})
    emptied = await api.send("PATCH", f"{FAQ}/{item['id']}", {"category": ""})

    assert moved.json()["category"] == "Service"
    assert ("category", "string_too_short") in codes(emptied)
    assert (await api.get(f"{FAQ}/categories")).json() == ["Service"]
