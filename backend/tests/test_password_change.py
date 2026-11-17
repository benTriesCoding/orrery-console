"""Changing your own password and the forced change after a reset (FR-USER-02).

A password set by an administrator (new account or reset) still logs in, but until the
user sets their own, every endpoint other than who-am-I, logout, language and the change
itself answers 403 password-change-required.
"""

import logging
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER, SESSION_COOKIE
from app.store.models import AdminUserRow, AuditLogRow
from tests.factories import TEST_PASSWORD, api_login, create_user, login_token

ME = "/api/v1/auth/me"
PASSWORD = "/api/v1/auth/me/password"
NEW_PASSWORD = "my-own-password-2"


async def _user(db: AsyncSession, *, must_change: bool = False) -> AdminUserRow:
    user = await create_user(db, username="region.user", role="region", region_ids=["r1"])
    user.must_change_password = must_change
    await db.commit()
    return user


async def _change(
    client: httpx.AsyncClient, csrf: str, current: str = TEST_PASSWORD, new: str = NEW_PASSWORD
) -> httpx.Response:
    body: dict[str, Any] = {"current_password": current, "new_password": new}
    return await client.post(PASSWORD, headers={CSRF_HEADER: csrf}, json=body)


def _field_codes(response: httpx.Response) -> list[tuple[str, str]]:
    return [(error["field"], error["code"]) for error in response.json()["errors"]]


async def test_a_password_set_by_an_admin_must_be_changed_first(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await _user(db, must_change=True)
    csrf = await api_login(client, "region.user")

    me = await client.get(ME)
    assert me.status_code == 200
    assert me.json()["user"]["must_change_password"] is True
    for path in ("/api/v1/regions", "/api/v1/auth/me/favorites"):
        blocked = await client.get(path)
        assert blocked.status_code == 403, path
        assert blocked.json()["type"] == "urn:orrery:problem:password-change-required"
    language = await client.patch(
        f"{ME}/preferences", headers={CSRF_HEADER: csrf}, json={"locale": "ko"}
    )
    assert language.status_code == 200

    changed = await _change(client, csrf)

    assert changed.status_code == 200, changed.text
    assert changed.json()["user"]["must_change_password"] is False
    assert changed.json()["csrf_token"] == csrf  # the same session goes on
    assert (await client.get("/api/v1/regions")).status_code == 200


async def test_a_new_password_ends_the_other_sessions_and_is_audited(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    user = await _user(db)
    other = await login_token(db, user.id)
    csrf = await api_login(client, "region.user")

    assert (await _change(client, csrf)).status_code == 200

    elsewhere = await client.get(ME, headers={"cookie": f"{SESSION_COOKIE}={other}"})
    assert elsewhere.status_code == 401
    assert (await client.get(ME)).status_code == 200
    await api_login(client, "region.user", NEW_PASSWORD)
    old = await client.post(
        "/api/v1/auth/login", json={"username": "region.user", "password": TEST_PASSWORD}
    )
    assert old.status_code == 401
    entries = (
        await db.scalars(select(AuditLogRow).where(AuditLogRow.action == "password_change"))
    ).all()
    assert [(e.entity_id, e.actor_user_id, e.before, e.after) for e in entries] == [
        (user.id, user.id, None, None)
    ]


async def test_a_wrong_current_password_counts_as_a_failed_login(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await _user(db)
    csrf = await api_login(client, "region.user")

    for _ in range(4):
        wrong = await _change(client, csrf, current="not-my-password")
        assert wrong.status_code == 422
        assert _field_codes(wrong) == [("current_password", "wrong_password")]
    assert (await client.get(ME)).status_code == 200

    fifth = await _change(client, csrf, current="not-my-password")

    assert fifth.status_code == 422
    assert (await client.get(ME)).status_code == 401  # locked: its sessions ended
    locked = await client.post(
        "/api/v1/auth/login", json={"username": "region.user", "password": TEST_PASSWORD}
    )
    assert locked.status_code == 401


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        (TEST_PASSWORD, ("new_password", "same_password")),
        ("too-short", ("new_password", "string_too_short")),
    ],
    ids=["same", "short"],
)
async def test_a_bad_new_password_is_refused(
    db: AsyncSession, client: httpx.AsyncClient, new: str, expected: tuple[str, str]
) -> None:
    await _user(db, must_change=True)
    csrf = await api_login(client, "region.user")

    response = await _change(client, csrf, new=new)

    assert response.status_code == 422
    assert _field_codes(response) == [expected]
    assert (await client.get(ME)).json()["user"]["must_change_password"] is True


async def test_changing_needs_a_login_and_the_csrf_token(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await _user(db)
    assert (await _change(client, "")).status_code == 401
    await api_login(client, "region.user")
    refused = await _change(client, "wrong-token")
    assert refused.status_code == 403
    assert refused.json()["type"] == "urn:orrery:problem:csrf-failed"


async def test_logs_never_contain_the_passwords(
    db: AsyncSession, client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    await _user(db)
    csrf = await api_login(client, "region.user")
    caplog.set_level(logging.DEBUG)

    await _change(client, csrf, current="wrong-password-9")
    await _change(client, csrf)

    logged = " ".join(str(vars(record)) for record in caplog.records)
    for secret in (TEST_PASSWORD, NEW_PASSWORD, "wrong-password-9"):
        assert secret not in logged
