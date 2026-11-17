"""Bulk actions on app content over HTTP (Phase 10.5, FR-LIST-08).

POST /content/<kind>/bulk turns the checked items ON or OFF, or deletes them, for notices,
top banners, spot bubbles and popups (FAQ has no checkboxes). Permissions per role are in
test_access_matrix.py. Here: all or nothing (an unknown ID changes nothing), ON checks
every image first, items already in the asked status are not counted or audited, delete
needs app_content.delete even with edit, and deleted items take their images with them.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import select

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.seed import seed_accounts
from app.store.models import AuditLogRow, PermissionGrantRow
from tests.test_home_content_api import BANNERS, BUBBLES, PNG, Api, codes, uploads

NOTICES = f"{API_V1_PREFIX}/content/notices"
POPUPS = f"{API_V1_PREFIX}/content/popups"
FAQ = f"{API_V1_PREFIX}/content/faq"
BODY = "<p>Text</p>"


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


async def statuses(api: Api, path: str, ids: list[str]) -> list[str]:
    found = []
    for item_id in ids:
        response = await api.get(f"{path}/{item_id}")
        assert response.status_code == 200, response.text
        found.append(response.json()["status"])
    return found


async def audit_actions(ids: list[str]) -> list[tuple[str, str | None]]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(
            select(AuditLogRow)
            .where(AuditLogRow.entity_id.in_(ids), AuditLogRow.action != "create")
            .order_by(AuditLogRow.ts)
        )
        return [(row.action, row.entity_id) for row in rows]


async def test_turn_on_and_off_counts_and_audits_only_what_changed(api: Api) -> None:
    await api.login()
    a = await api.new(NOTICES, "A", body=BODY)
    b = await api.new(NOTICES, "B", body=BODY, status="on")

    on = await api.send("POST", f"{NOTICES}/bulk", {"action": "on", "ids": [a, b, a]})

    assert on.status_code == 200, on.text
    assert on.json() == {"action": "on", "changed": 1}  # b was ON already; a sent twice
    assert await statuses(api, NOTICES, [a, b]) == ["on", "on"]
    assert await audit_actions([a, b]) == [("status_change", a)]

    off = await api.send("POST", f"{NOTICES}/bulk", {"action": "off", "ids": [a, b]})

    assert off.json() == {"action": "off", "changed": 2}
    assert await statuses(api, NOTICES, [a, b]) == ["off", "off"]


async def test_an_unknown_or_foreign_id_changes_nothing(api: Api) -> None:
    await api.login()
    notice = await api.new(NOTICES, "Notice", body=BODY)
    bubble = await api.new(BUBBLES, "Bubble")

    unknown = await api.send("POST", f"{NOTICES}/bulk", {"action": "on", "ids": [notice, "x"]})
    other_kind = await api.send("POST", f"{NOTICES}/bulk", {"action": "delete", "ids": [bubble]})

    assert unknown.status_code == other_kind.status_code == 404
    assert await statuses(api, NOTICES, [notice]) == ["off"]
    assert await statuses(api, BUBBLES, [bubble]) == ["off"]


async def test_turning_on_checks_every_image_first(api: Api) -> None:
    await api.login()
    with_image = await api.new(BANNERS, "With image")
    await api.upload(f"{BANNERS}/{with_image}/image", PNG)
    without = await api.new(BANNERS, "Without image")
    text_popup = await api.new(POPUPS, "Text", popup_type="text", body=BODY)
    image_popup = await api.new(POPUPS, "Image", popup_type="image")

    banners = await api.send(
        "POST", f"{BANNERS}/bulk", {"action": "on", "ids": [with_image, without]}
    )
    popups = await api.send(
        "POST", f"{POPUPS}/bulk", {"action": "on", "ids": [text_popup, image_popup]}
    )

    assert codes(banners) == codes(popups) == {("ids", "images_required")}
    assert banners.json()["errors"][0]["params"] == {"count": 1}
    assert await statuses(api, BANNERS, [with_image, without]) == ["off", "off"]
    assert await statuses(api, POPUPS, [text_popup]) == ["off"]
    # Spot bubbles and text popups need no image.
    bubble = await api.new(BUBBLES, "Bubble")
    fine = await api.send("POST", f"{BUBBLES}/bulk", {"action": "on", "ids": [bubble]})
    text_only = await api.send("POST", f"{POPUPS}/bulk", {"action": "on", "ids": [text_popup]})
    assert fine.json()["changed"] == text_only.json()["changed"] == 1


async def test_delete_removes_items_their_images_and_is_audited(api: Api) -> None:
    await api.login()
    before = uploads()
    a = await api.new(BUBBLES, "A")
    b = await api.new(BUBBLES, "B")
    await api.upload(f"{BUBBLES}/{a}/image", PNG)
    assert len(uploads() - before) == 1

    deleted = await api.send("POST", f"{BUBBLES}/bulk", {"action": "delete", "ids": [a, b]})

    assert deleted.json() == {"action": "delete", "changed": 2}
    assert (await api.get(f"{BUBBLES}/{a}")).status_code == 404
    assert (await api.get(f"{BUBBLES}/{b}")).status_code == 404
    assert uploads() == before
    actions = await audit_actions([a, b])
    assert sorted(actions) == sorted([("update", a), ("delete", a), ("delete", b)])


async def test_delete_needs_the_delete_permission_even_with_edit(api: Api) -> None:
    await api.login()
    notice = await api.new(NOTICES, "Notice", body=BODY)
    async with get_sessionmaker()() as session:
        session.add(
            PermissionGrantRow(role="region", module="app_content", actions=["view", "edit"])
        )
        await session.commit()
    await api.login("region")

    on = await api.send("POST", f"{NOTICES}/bulk", {"action": "on", "ids": [notice]})
    delete = await api.send("POST", f"{NOTICES}/bulk", {"action": "delete", "ids": [notice]})

    assert on.status_code == 200, on.text
    assert delete.status_code == 403
    assert await statuses(api, NOTICES, [notice]) == ["on"]


@pytest.mark.parametrize(
    "body",
    [
        {"action": "on", "ids": []},
        {"action": "on", "ids": [f"id-{n}" for n in range(101)]},
        {"action": "publish", "ids": ["a"]},
        {"action": "on"},
    ],
)
async def test_invalid_bulk_bodies_are_rejected(api: Api, body: dict[str, object]) -> None:
    await api.login()

    response = await api.send("POST", f"{NOTICES}/bulk", body)

    assert response.status_code == 422


async def test_faq_has_no_bulk_actions(api: Api) -> None:
    await api.login()

    response = await api.send("POST", f"{FAQ}/bulk", {"action": "on", "ids": ["a"]})

    assert response.status_code in {404, 405}
