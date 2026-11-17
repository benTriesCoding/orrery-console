"""GET and PUT /auth/me/favorites: the sidebar's starred pages (FR-SHELL-02).

Covered: the list starts empty, keeps the order it was given, is replaced as a whole,
is each user's own, drops keys listed twice, checks the keys and the length, needs the
CSRF token to change, and is removed with the account. Anonymous callers get 401
(test_access_matrix.py).
"""

from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER
from app.schemas.auth import MAX_FAVORITES
from app.store.models import AdminUserRow, FavoriteRow
from tests.factories import api_login, create_user

FAVORITES = "/api/v1/auth/me/favorites"


async def _put(client: httpx.AsyncClient, csrf: str, keys: list[Any]) -> httpx.Response:
    return await client.put(FAVORITES, headers={CSRF_HEADER: csrf}, json={"page_keys": keys})


async def test_the_list_starts_empty_keeps_its_order_and_is_replaced(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await create_user(db, username="region.user", role="region", region_ids=["r1"])
    csrf = await api_login(client, "region.user")

    empty = await client.get(FAVORITES)
    first = await _put(client, csrf, ["vehicles", "tripHistoryMap", "dashboard"])
    read = await client.get(FAVORITES)
    replaced = await _put(client, csrf, ["dashboard", "vehicles", "dashboard"])
    cleared = await _put(client, csrf, [])

    assert empty.status_code == 200 and empty.json() == {"page_keys": []}
    assert first.status_code == 200, first.text
    assert first.json() == read.json() == {"page_keys": ["vehicles", "tripHistoryMap", "dashboard"]}
    assert replaced.json() == {"page_keys": ["dashboard", "vehicles"]}  # twice is kept once
    assert cleared.json() == {"page_keys": []}


async def test_each_user_has_their_own_list(db: AsyncSession, client: httpx.AsyncClient) -> None:
    await create_user(db, username="first.user", role="admin")
    await create_user(db, username="second.user", role="counselor", region_ids=["r1"])

    first_csrf = await api_login(client, "first.user")
    await _put(client, first_csrf, ["accounts"])
    second_csrf = await api_login(client, "second.user")  # the client now has their cookie
    second_before = await client.get(FAVORITES)
    await _put(client, second_csrf, ["calls"])
    await api_login(client, "first.user")
    first_after = await client.get(FAVORITES)

    assert second_before.json() == {"page_keys": []}
    assert first_after.json() == {"page_keys": ["accounts"]}


@pytest.mark.parametrize(
    ("keys", "code"),
    [
        (["Vehicles"], "string_pattern_mismatch"),
        (["trip-history"], "string_pattern_mismatch"),
        ([""], "string_pattern_mismatch"),
        (["a" * 51], "string_pattern_mismatch"),
        ([f"page{index}" for index in range(MAX_FAVORITES + 1)], "too_long"),
    ],
    ids=["capital", "dash", "empty", "too_long_key", "too_many"],
)
async def test_wrong_lists_get_field_errors(
    db: AsyncSession, client: httpx.AsyncClient, keys: list[str], code: str
) -> None:
    await create_user(db, username="region.user", role="region", region_ids=["r1"])
    csrf = await api_login(client, "region.user")

    response = await _put(client, csrf, keys)

    assert response.status_code == 422, response.text
    assert code in {error["code"] for error in response.json()["errors"]}
    assert (await client.get(FAVORITES)).json() == {"page_keys": []}  # nothing was stored


async def test_changing_the_list_needs_the_csrf_token(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await create_user(db, username="region.user", role="region", region_ids=["r1"])
    await api_login(client, "region.user")

    response = await client.put(FAVORITES, json={"page_keys": ["vehicles"]})

    assert response.status_code == 403
    assert response.json()["type"] == "urn:orrery:problem:csrf-failed"


async def test_favorites_go_with_the_account(db: AsyncSession, client: httpx.AsyncClient) -> None:
    user = await create_user(db, username="region.user", role="region", region_ids=["r1"])
    csrf = await api_login(client, "region.user")
    await _put(client, csrf, ["vehicles", "drivers"])
    stored = await db.scalar(select(func.count()).select_from(FavoriteRow))

    await db.execute(delete(AdminUserRow).where(AdminUserRow.id == user.id))
    await db.commit()

    left = await db.scalar(select(func.count()).select_from(FavoriteRow))
    assert (stored, left) == (2, 0)
