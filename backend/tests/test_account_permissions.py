"""The permission editor over HTTP (Phase 9.2, FR-USER-03).

Permissions per role are in test_access_matrix.py. Here: the grid (modules, the actions
each can have, role defaults, the account's own settings), that a setting really grants or
takes away access from the next request, that the role's defaults store nothing, the
checks on modules and actions, your own permissions, a role change clearing the settings,
and the audit entries.
"""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.seed import seed_accounts
from app.store.models import PermissionGrantRow
from tests.test_accounts_api import ACCOUNTS, Api, _audit

MODULES = [
    "dashboard",
    "operations",
    "fleet",
    "app_content",
    "map",
    "customer_center",
    "accounts",
    "passengers",
    "statistics",
    "administration",
    "pii",
]
CHARTS = f"{API_V1_PREFIX}/stats/charts"  # statistics.view


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    """The demo accounts, logged in as the administrator (as in test_accounts_api.py)."""
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        region = await region_id_by_code(session, "DJ")
        assert region is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            api = Api(http, region, hanbit="")
            await api.login("demo.admin")
            yield api
    await dispose_engine()


async def _id(api: Api, username: str) -> str:
    response = await api.http.get(ACCOUNTS, params={"q": username, "q_field": "username"})
    return str(response.json()["items"][0]["id"])


async def _put(api: Api, account_id: str, modules: list[dict[str, Any]]) -> httpx.Response:
    return await api.send("PUT", f"{ACCOUNTS}/{account_id}/permissions", {"modules": modules})


def _rows(response: httpx.Response) -> dict[str, dict[str, Any]]:
    assert response.status_code == 200, response.text
    return {row["module"]: row for row in response.json()["modules"]}


async def _stored(account_id: str) -> dict[str, list[str]]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(
            select(PermissionGrantRow).where(PermissionGrantRow.user_id == account_id)
        )
        return {row.module: row.actions for row in rows.all()}


async def test_the_grid_shows_every_module_with_the_role_defaults(api: Api) -> None:
    region = await _id(api, "demo.region")
    response = await api.http.get(f"{ACCOUNTS}/{region}/permissions")

    rows = _rows(response)
    assert list(rows) == MODULES
    assert response.json()["role"] == "region"
    assert rows["fleet"] == {
        "module": "fleet",
        "available": ["view", "create", "edit", "delete", "export"],
        "defaults": ["view", "export"],
        "actions": ["view", "export"],
        "custom": False,
    }
    assert rows["statistics"]["available"] == ["view", "export"]
    assert rows["dashboard"]["available"] == ["view"]
    assert rows["pii"]["available"] == ["reveal"]
    assert rows["accounts"]["actions"] == []


async def test_a_setting_grants_and_takes_away_access_from_the_next_request(api: Api) -> None:
    counselor = await _id(api, "demo.counselor")
    response = await _put(api, counselor, [{"module": "statistics", "actions": ["view"]}])

    rows = _rows(response)
    assert rows["statistics"]["actions"] == ["view"]
    assert rows["statistics"]["defaults"] == []
    assert rows["statistics"]["custom"] is True
    assert rows["fleet"]["custom"] is False
    listed = await api.http.get(ACCOUNTS, params={"sort": "username:asc"})
    custom = {item["username"]: item["custom_permissions"] for item in listed.json()["items"]}
    assert custom == {
        "demo.admin": False,
        "demo.counselor": True,
        "demo.operator": False,
        "demo.region": False,
    }

    region = await _id(api, "demo.region")
    taken = await _put(api, region, [{"module": "statistics", "actions": []}])
    assert _rows(taken)["statistics"]["actions"] == []

    await api.login("demo.counselor")
    me = (await api.http.get(f"{API_V1_PREFIX}/auth/me")).json()["user"]
    assert "statistics.view" in me["permissions"]
    assert "statistics.export" not in me["permissions"]
    assert (await api.http.get(CHARTS)).status_code == 200
    await api.login("demo.region")
    assert (await api.http.get(CHARTS)).status_code == 403


async def test_the_role_defaults_store_nothing_and_a_new_list_replaces_the_old(api: Api) -> None:
    region = await _id(api, "demo.region")
    first = [
        {"module": "fleet", "actions": ["view", "edit", "create"]},
        {"module": "pii", "actions": ["reveal"]},
        {"module": "map", "actions": ["view"]},  # the role's default
    ]
    rows = _rows(await _put(api, region, first))
    assert rows["fleet"]["actions"] == ["view", "create", "edit"]  # always in this order
    assert rows["map"]["custom"] is False
    overrides = {"fleet": ["view", "create", "edit"], "pii": ["reveal"]}
    assert await _stored(region) == overrides

    again = await _put(api, region, [{"module": "pii", "actions": ["reveal", "reveal"]}])
    assert _rows(again)["fleet"]["custom"] is False  # left out: back to the role's defaults
    assert await _stored(region) == {"pii": ["reveal"]}

    await _put(api, region, [{"module": "pii", "actions": ["reveal"]}])  # no change
    entries = await _audit(region)
    assert [(entry.action, entry.before, entry.after) for entry in entries] == [
        ("update", {"permissions": {}}, {"permissions": overrides}),
        ("update", {"permissions": overrides}, {"permissions": {"pii": ["reveal"]}}),
    ]


@pytest.mark.parametrize(
    ("modules", "expected"),
    [
        (
            [{"module": "fleet", "actions": ["view"]}, {"module": "fleet", "actions": []}],
            [("modules.1.module", "module_twice")],
        ),
        (
            [{"module": "fleet", "actions": ["reveal"]}],
            [("modules.0.actions", "action_not_available")],
        ),
        ([{"module": "pii", "actions": ["view"]}], [("modules.0.actions", "action_not_available")]),
        ([{"module": "statistics", "actions": ["export"]}], [("modules.0.actions", "needs_view")]),
        ([{"module": "weather", "actions": []}], [("modules.0.module", "enum")]),
    ],
    ids=["twice", "reveal", "pii-view", "no-view", "module"],
)
async def test_a_bad_setting_gets_a_field_error(
    api: Api, modules: list[dict[str, Any]], expected: list[tuple[str, str]]
) -> None:
    region = await _id(api, "demo.region")
    response = await _put(api, region, modules)

    assert response.status_code == 422, response.text
    errors = [(error["field"], error["code"]) for error in response.json()["errors"]]
    assert errors == expected
    assert await _stored(region) == {}


async def test_nobody_changes_their_own_permissions(api: Api) -> None:
    admin = await _id(api, "demo.admin")
    own = await _put(api, admin, [{"module": "pii", "actions": []}])
    assert own.status_code == 409
    assert own.json()["type"] == "urn:orrery:problem:account-conflict"
    assert (await api.http.get(f"{ACCOUNTS}/{admin}/permissions")).status_code == 200

    missing = await _put(api, "no-such-account", [])
    assert missing.status_code == 404
    assert (await api.http.get(f"{ACCOUNTS}/no-such-account/permissions")).status_code == 404


async def test_a_new_role_starts_from_its_own_defaults(api: Api) -> None:
    counselor = await _id(api, "demo.counselor")
    await _put(api, counselor, [{"module": "statistics", "actions": ["view"]}])

    response = await api.send(
        "PATCH", f"{ACCOUNTS}/{counselor}", {"role": "region", "region_ids": [api.region]}
    )

    assert response.status_code == 200, response.text
    assert response.json()["custom_permissions"] is False
    assert await _stored(counselor) == {}
    rows = _rows(await api.http.get(f"{ACCOUNTS}/{counselor}/permissions"))
    assert rows["statistics"]["actions"] == ["view", "export"]
    last = (await _audit(counselor))[-1]
    assert last.before is not None and last.after is not None
    assert last.before["permissions"] == {"statistics": ["view"]}
    assert last.after["permissions"] == {}
    assert (last.before["role"], last.after["role"]) == ("counselor", "region")
