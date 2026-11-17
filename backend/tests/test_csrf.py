"""CSRF protection on state-changing requests (NFR-SEC-02, requirements 7.1).

A test-only router stands in for future write endpoints (vehicles in Phase 5).
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER, get_current_user
from app.core.config import API_V1_PREFIX
from app.core.db import dispose_engine
from app.core.permissions import CurrentUser
from app.main import create_app
from tests.factories import TEST_PASSWORD, create_user

probe = APIRouter(prefix="/probe")


@probe.api_route("/thing", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def probe_thing(user: CurrentUser = Depends(get_current_user)) -> dict[str, str]:
    return {"user_id": user.id}


@pytest.fixture
async def probe_client(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.include_router(probe, prefix=API_V1_PREFIX)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    await dispose_engine()


async def _login(db: AsyncSession, client: httpx.AsyncClient, username: str) -> str:
    """Log in through the real endpoint; returns the CSRF token."""
    await create_user(db, username=username, role="admin")
    response = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200
    return str(response.json()["csrf_token"])


THING = "/api/v1/probe/thing"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_writes_need_the_csrf_token(
    db: AsyncSession, probe_client: httpx.AsyncClient, method: str
) -> None:
    csrf = await _login(db, probe_client, "csrf.user")

    missing = await probe_client.request(method, THING)
    wrong = await probe_client.request(method, THING, headers={CSRF_HEADER: "x" * 43})
    right = await probe_client.request(method, THING, headers={CSRF_HEADER: csrf})

    for response in (missing, wrong):
        assert response.status_code == 403
        assert response.json()["type"] == "urn:orrery:problem:csrf-failed"
    assert right.status_code == 200


async def test_reads_do_not_need_the_csrf_token(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    await _login(db, probe_client, "csrf.user")

    response = await probe_client.get(THING)

    assert response.status_code == 200


async def test_another_sessions_token_is_rejected(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    other_csrf = await _login(db, probe_client, "first.user")
    await _login(db, probe_client, "second.user")  # the cookie now belongs to second.user

    response = await probe_client.post(THING, headers={CSRF_HEADER: other_csrf})

    assert response.status_code == 403


async def test_no_session_is_401_before_csrf_is_checked(probe_client: httpx.AsyncClient) -> None:
    response = await probe_client.post(THING)

    assert response.status_code == 401


async def test_login_itself_needs_no_csrf_token(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    await create_user(db, username="fresh.user", role="admin")

    response = await probe_client.post(
        "/api/v1/auth/login", json={"username": "fresh.user", "password": TEST_PASSWORD}
    )

    assert response.status_code == 200


async def test_openapi_offers_the_csrf_header_in_authorize(client: httpx.AsyncClient) -> None:
    schema = (await client.get("/api/v1/openapi.json")).json()

    scheme = schema["components"]["securitySchemes"]["CsrfToken"]
    assert (scheme["type"], scheme["in"], scheme["name"]) == ("apiKey", "header", CSRF_HEADER)
