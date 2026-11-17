"""Request dependencies: session cookie, permission check, region/operator scope (2.3).

The real endpoints arrive in 2.4+; here a small test-only router ("probe")
exercises each dependency through real HTTP requests.
"""

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    SESSION_COOKIE,
    get_current_user,
    get_listing_scope,
    get_region_scope,
    require_permission,
)
from app.core.config import API_V1_PREFIX
from app.core.db import dispose_engine, utcnow
from app.core.errors import PROBLEM_JSON
from app.core.permissions import Action, CurrentUser, Module
from app.main import create_app
from app.providers.errors import NotFoundError
from app.schemas.query import RegionScope
from app.store.models import AdminSessionRow
from app.store.sessions import idle_timeout
from tests.factories import create_user, login_token

probe = APIRouter(prefix="/probe")


@probe.get("/me")
async def probe_me(user: CurrentUser = Depends(get_current_user)) -> dict[str, str]:
    return {"id": user.id, "role": user.role.value}


@probe.get("/fleet-edit")
async def probe_fleet_edit(
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
) -> dict[str, bool]:
    return {"ok": True}


@probe.get("/scope")
async def probe_scope(scope: RegionScope = Depends(get_region_scope)) -> dict[str, object]:
    return {"region_ids": sorted(scope.region_ids), "operator_id": scope.operator_id}


@probe.get("/listing-scope")
async def probe_listing_scope(scope: RegionScope = Depends(get_listing_scope)) -> dict[str, bool]:
    return {"all_regions": scope.all_regions}


@probe.get("/operators/{operator_id}")
async def probe_operator(
    operator_id: str, scope: RegionScope = Depends(get_region_scope)
) -> dict[str, str]:
    # What a provider does for an operator outside the scope: the same 404 as "missing".
    if not scope.allows_operator(operator_id):
        raise NotFoundError("operator", operator_id)
    return {"operator_id": operator_id}


@pytest.fixture
async def probe_client(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.include_router(probe, prefix=API_V1_PREFIX)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    await dispose_engine()


async def _login(db: AsyncSession, client: httpx.AsyncClient, role: str, **fields: Any) -> str:
    user = await create_user(db, username=f"{role}.user", role=role, **fields)
    client.cookies.set(SESSION_COOKIE, await login_token(db, user.id))
    return user.id


# ---------------------------------------------------------------- authentication


@pytest.mark.parametrize("cookie", [None, "not-a-real-session"])
async def test_no_valid_session_is_401(probe_client: httpx.AsyncClient, cookie: str | None) -> None:
    if cookie:
        probe_client.cookies.set(SESSION_COOKIE, cookie)

    response = await probe_client.get("/api/v1/probe/me")

    assert response.status_code == 401
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.json()["type"] == "urn:orrery:problem:unauthenticated"


async def test_valid_session_identifies_the_user(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    user_id = await _login(db, probe_client, "counselor", region_ids=["r1"])

    response = await probe_client.get("/api/v1/probe/me")

    assert response.status_code == 200
    assert response.json() == {"id": user_id, "role": "counselor"}


async def test_deactivated_account_is_logged_out(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    await _login(db, probe_client, "region", region_ids=["r1"], is_active=False)

    response = await probe_client.get("/api/v1/probe/me")

    assert response.status_code == 401
    assert await db.scalar(select(func.count()).select_from(AdminSessionRow)) == 0


async def test_idle_session_is_rejected(db: AsyncSession, probe_client: httpx.AsyncClient) -> None:
    await _login(db, probe_client, "region", region_ids=["r1"])
    session = await db.scalar(select(AdminSessionRow))
    assert session is not None
    session.last_seen_at = utcnow() - idle_timeout() - timedelta(minutes=1)
    await db.commit()

    response = await probe_client.get("/api/v1/probe/me")

    assert response.status_code == 401


# ---------------------------------------------------------------- permissions


@pytest.mark.parametrize(
    ("role", "status"), [("admin", 200), ("operator", 200), ("region", 403), ("counselor", 403)]
)
async def test_permission_check(
    db: AsyncSession, probe_client: httpx.AsyncClient, role: str, status: int
) -> None:
    await _login(db, probe_client, role, region_ids=["r1"], operator_id="op-a")

    response = await probe_client.get("/api/v1/probe/fleet-edit")

    assert response.status_code == status
    if status == 403:
        assert response.json()["type"] == "urn:orrery:problem:forbidden"


# ---------------------------------------------------------------- scope


async def test_region_scope_follows_the_users_regions(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    await _login(db, probe_client, "region", region_ids=["r1", "r2"], default_region_id="r2")

    default = await probe_client.get("/api/v1/probe/scope")
    chosen = await probe_client.get("/api/v1/probe/scope", params={"region_id": "r1"})
    outside = await probe_client.get("/api/v1/probe/scope", params={"region_id": "r9"})

    assert default.json() == {"region_ids": ["r2"], "operator_id": None}
    assert chosen.json() == {"region_ids": ["r1"], "operator_id": None}
    assert outside.status_code == 404
    assert outside.json()["type"] == "urn:orrery:problem:not-found"


async def test_admin_scope_and_listing(db: AsyncSession, probe_client: httpx.AsyncClient) -> None:
    await _login(db, probe_client, "admin", region_ids=[])

    any_region = await probe_client.get("/api/v1/probe/scope", params={"region_id": "r9"})
    no_region = await probe_client.get("/api/v1/probe/scope")
    listing = await probe_client.get("/api/v1/probe/listing-scope")

    assert any_region.json()["region_ids"] == ["r9"]
    assert no_region.status_code == 422
    assert no_region.json()["type"] == "urn:orrery:problem:region-required"
    assert listing.json() == {"all_regions": True}


async def test_operator_sees_only_its_own_operator(
    db: AsyncSession, probe_client: httpx.AsyncClient
) -> None:
    await _login(db, probe_client, "operator", region_ids=["r1"], operator_id="op-a")

    own = await probe_client.get("/api/v1/probe/operators/op-a")
    other = await probe_client.get("/api/v1/probe/operators/op-b")

    assert own.status_code == 200
    assert other.status_code == 404
    assert other.json()["detail"] == "operator not found"


async def test_openapi_documents_the_session_cookie(probe_client: httpx.AsyncClient) -> None:
    schema = (await probe_client.get("/api/v1/openapi.json")).json()

    scheme = schema["components"]["securitySchemes"]["SessionCookie"]
    assert (scheme["type"], scheme["in"], scheme["name"]) == ("apiKey", "cookie", SESSION_COOKIE)
