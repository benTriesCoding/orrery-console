"""POST /auth/login, POST /auth/logout, GET /auth/me and lockout (FR-AUTH-01..03)."""

import logging
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER, SESSION_COOKIE
from app.api.v1.auth import LOGIN_FAILED_MESSAGE
from app.core.config import get_settings
from app.core.db import utcnow
from app.store.models import AdminSessionRow, AdminUserRow
from tests.factories import TEST_PASSWORD, create_user

LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


async def _region_user(db: AsyncSession, **fields: Any) -> AdminUserRow:
    return await create_user(db, username="region.user", role="region", region_ids=["r1"], **fields)


async def _login(client: httpx.AsyncClient, password: str = TEST_PASSWORD) -> httpx.Response:
    return await client.post(LOGIN, json={"username": "region.user", "password": password})


def _without_request_id(response: httpx.Response) -> dict[str, Any]:
    body = dict(response.json())
    body.pop("request_id", None)
    return body


# ---------------------------------------------------------------- login


async def test_login_sets_a_safe_cookie_and_returns_the_user(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    user = await _region_user(db)

    response = await _login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == user.id
    assert body["user"]["role"] == "region"
    assert body["user"]["region_ids"] == ["r1"]
    assert "fleet.view" in body["user"]["permissions"]
    assert "password_hash" not in body["user"]
    assert len(body["csrf_token"]) == 43

    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api" in cookie
    assert "Secure" not in cookie  # COOKIE_SECURE=false for local http


async def test_me_returns_the_same_user_and_csrf_token(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await _region_user(db)
    login = (await _login(client)).json()

    response = await client.get(ME)

    assert response.status_code == 200
    assert response.json() == login


async def test_me_without_login_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get(ME)

    assert response.status_code == 401


async def test_successful_login_records_time_and_clears_failures(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    user = await _region_user(db)
    await _login(client, "wrong-password-1")

    await _login(client)

    await db.refresh(user)
    assert user.last_login_at is not None
    assert user.failed_login_count == 0
    assert user.first_failed_login_at is None


async def test_cookie_is_secure_when_configured(
    db: AsyncSession, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _region_user(db)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    get_settings.cache_clear()

    response = await _login(client)

    assert "Secure" in response.headers["set-cookie"]


# ---------------------------------------------------------------- one generic failure


async def test_every_failure_looks_the_same(db: AsyncSession, client: httpx.AsyncClient) -> None:
    await _region_user(db)
    await create_user(db, username="inactive.user", role="region", is_active=False)

    wrong_password = await _login(client, "wrong-password-1")
    unknown_user = await client.post(
        LOGIN, json={"username": "nobody.here", "password": TEST_PASSWORD}
    )
    inactive = await client.post(
        LOGIN, json={"username": "inactive.user", "password": TEST_PASSWORD}
    )

    for response in (wrong_password, unknown_user, inactive):
        assert response.status_code == 401
        assert "set-cookie" not in response.headers
    assert _without_request_id(wrong_password) == {
        "type": "urn:orrery:problem:login-failed",
        "title": "Login failed",
        "status": 401,
        "detail": LOGIN_FAILED_MESSAGE,
    }
    assert _without_request_id(unknown_user) == _without_request_id(wrong_password)
    assert _without_request_id(inactive) == _without_request_id(wrong_password)


async def test_missing_fields_are_a_validation_error(client: httpx.AsyncClient) -> None:
    response = await client.post(LOGIN, json={"username": "region.user"})

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "password"


# ---------------------------------------------------------------- lockout


async def test_five_failures_lock_the_account(db: AsyncSession, client: httpx.AsyncClient) -> None:
    user = await _region_user(db)

    for _ in range(5):
        assert (await _login(client, "wrong-password-1")).status_code == 401
    locked = await _login(client)  # the right password, but locked

    assert locked.status_code == 401
    assert locked.json()["detail"] == LOGIN_FAILED_MESSAGE
    await db.refresh(user)
    assert user.locked_until is not None
    assert user.locked_until - utcnow() > timedelta(minutes=14)


async def test_lock_expires_after_15_minutes(db: AsyncSession, client: httpx.AsyncClient) -> None:
    user = await _region_user(db)
    user.locked_until = utcnow() - timedelta(seconds=1)
    await db.commit()

    response = await _login(client)

    assert response.status_code == 200
    await db.refresh(user)
    assert user.locked_until is None


async def test_failures_older_than_15_minutes_do_not_count(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    user = await _region_user(db)
    user.failed_login_count = 4
    user.first_failed_login_at = utcnow() - timedelta(minutes=16)
    await db.commit()

    await _login(client, "wrong-password-1")

    await db.refresh(user)
    assert user.locked_until is None
    assert user.failed_login_count == 1  # a new 15-minute window started


# ---------------------------------------------------------------- logout


async def test_logout_ends_the_session_on_the_server(
    db: AsyncSession, client: httpx.AsyncClient
) -> None:
    await _region_user(db)
    csrf = (await _login(client)).json()["csrf_token"]
    stolen_token = client.cookies.get(SESSION_COOKIE)

    response = await client.post(LOGOUT, headers={CSRF_HEADER: csrf})

    assert response.status_code == 204
    assert 'orrery_session=""' in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert await db.scalar(select(func.count()).select_from(AdminSessionRow)) == 0
    # Even a copy of the old cookie no longer works.
    assert stolen_token
    client.cookies.set(SESSION_COOKIE, stolen_token)
    assert (await client.get(ME)).status_code == 401


async def test_logout_needs_the_csrf_token(db: AsyncSession, client: httpx.AsyncClient) -> None:
    await _region_user(db)
    await _login(client)

    response = await client.post(LOGOUT)

    assert response.status_code == 403
    assert (await client.get(ME)).status_code == 200  # still logged in


async def test_logout_without_login_is_401(client: httpx.AsyncClient) -> None:
    response = await client.post(LOGOUT)

    assert response.status_code == 401


# ---------------------------------------------------------------- privacy


async def test_logs_never_contain_passwords_tokens_or_usernames(
    db: AsyncSession, client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    await _region_user(db)
    caplog.set_level(logging.DEBUG)

    await _login(client, "wrong-password-1")
    ok = await _login(client)
    await client.get(ME)

    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert TEST_PASSWORD not in logged
    assert "wrong-password-1" not in logged
    assert ok.json()["csrf_token"] not in logged
    assert str(client.cookies.get(SESSION_COOKIE)) not in logged
    assert "region.user" not in logged
