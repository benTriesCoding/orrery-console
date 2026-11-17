"""Accounts over HTTP (Phase 9.1, FR-USER-01/02).

Permissions per role are in test_access_matrix.py; changing your own password in
test_password_change.py. Here: the list (names, filters, search, sort, total), registering
an account with a temporary password, the checks on role, regions and operator, partial
edits, deactivating and activating, password resets, the guards that keep an active admin,
and the audit entries, which never hold a password or a name.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER, SESSION_COOKIE
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker, utcnow
from app.main import create_app
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import seed_accounts
from app.store.models import AdminUserRow, AuditLogRow, PermissionGrantRow
from tests.factories import api_login, login_token

ACCOUNTS = f"{API_V1_PREFIX}/accounts"
TEMPORARY = "temporary-pass-01"
RESET = "reset-password-02"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    csrf: str = ""

    async def login(self, username: str, password: str | None = None) -> None:
        if password is None:
            role = username.removeprefix("demo.")
            password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, username, password)

    async def send(self, method: str, path: str, body: dict[str, Any]) -> httpx.Response:
        return await self.http.request(method, path, headers={CSRF_HEADER: self.csrf}, json=body)

    async def create(self, **changes: Any) -> dict[str, Any]:
        response = await self.send("POST", ACCOUNTS, new_account(self.region, **changes))
        assert response.status_code == 201, response.text
        return dict(response.json())


def new_account(region: str, **changes: Any) -> dict[str, Any]:
    return {
        "username": "test.region",
        "password": TEMPORARY,
        "display_name": "Test Region Officer",
        "role": "region",
        "region_ids": [region],
        "locale": "ko",
        **changes,
    }


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        hanbit = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert hanbit is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            api = Api(http, dj, hanbit)
            await api.login("demo.admin")
            yield api
    await dispose_engine()


async def _audit(entity_id: str) -> list[AuditLogRow]:
    """The account's audit entries, logins and logouts left out."""
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(
            AuditLogRow.entity_id == entity_id, AuditLogRow.action.not_in(("login", "logout"))
        )
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def _session_of(account_id: str) -> str:
    """A logged-in session of the account (its cookie token), made directly in the store."""
    async with get_sessionmaker()() as session:
        return await login_token(session, account_id)


async def _me_with(api: Api, token: str) -> int:
    response = await api.http.get(
        f"{API_V1_PREFIX}/auth/me", headers={"cookie": f"{SESSION_COOKIE}={token}"}
    )
    return response.status_code


async def _login_status(api: Api, username: str, password: str) -> int:
    body = {"username": username, "password": password}
    return (await api.http.post(f"{API_V1_PREFIX}/auth/login", json=body)).status_code


def _usernames(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["username"] for item in response.json()["items"]]


# ---------------------------------------------------------------- list


async def test_the_list_shows_every_account_with_its_operator_and_no_password(api: Api) -> None:
    response = await api.http.get(ACCOUNTS, params={"sort": "username:asc"})

    assert _usernames(response) == ["demo.admin", "demo.counselor", "demo.operator", "demo.region"]
    body = response.json()
    assert body["total"] == 4
    operator = next(item for item in body["items"] if item["role"] == "operator")
    assert operator["affiliation_operator_name"] == "Hanbit Transit"
    assert operator["region_ids"] == [api.region]
    admin = body["items"][0]
    assert admin["region_ids"] == []
    assert admin["must_change_password"] is False
    assert admin["is_locked"] is False
    assert admin["last_login_at"] is not None  # logged in by the fixture
    for item in body["items"]:
        assert {"password", "password_hash"}.isdisjoint(item)


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"role": "operator"}, ["demo.operator"]),
        ({"is_active": "false"}, ["test.region"]),
        ({"region": "region-elsewhere"}, ["demo.admin"]),  # admins work in every region
        ({"q": "COUNSEL"}, ["demo.counselor"]),
        ({"q": "officer", "q_field": "display_name"}, ["test.region", "demo.region"]),
        ({"q": "officer", "q_field": "username"}, []),
        ({"sort": "last_login_at:desc,username:desc"}, None),
    ],
    ids=["role", "inactive", "region", "q", "q-name", "q-user", "sort"],
)
async def test_filters_search_and_sort(
    api: Api, params: dict[str, str], expected: list[str] | None
) -> None:
    created = await api.create()
    async with get_sessionmaker()() as session:
        row = await session.get(AdminUserRow, created["id"])
        assert row is not None
        row.is_active = False
        await session.commit()

    names = _usernames(await api.http.get(ACCOUNTS, params=params))

    if expected is None:  # the admin logged in; the rest never did: last, by username desc
        expected = ["demo.admin", "test.region", "demo.region", "demo.operator", "demo.counselor"]
    assert names == expected


async def test_the_newest_account_comes_first_and_pages_keep_the_total(api: Api) -> None:
    await api.create()

    response = await api.http.get(ACCOUNTS, params={"page_size": 10})
    assert _usernames(response)[0] == "test.region"
    second = await api.http.get(ACCOUNTS, params={"page": 2, "page_size": 10})
    assert second.json()["items"] == []
    assert second.json()["total"] == 5


async def test_unknown_account_is_404(api: Api) -> None:
    response = await api.http.get(f"{ACCOUNTS}/no-such-account")
    assert response.status_code == 404
    assert response.json()["type"] == "urn:orrery:problem:not-found"


# ---------------------------------------------------------------- create


async def test_a_new_account_must_change_its_password_and_is_audited(api: Api) -> None:
    created = await api.create()

    assert created["must_change_password"] is True
    assert created["is_active"] is True
    assert created["default_region_id"] == api.region
    assert created["locale"] == "ko"
    assert "password" not in created
    fetched = await api.http.get(f"{ACCOUNTS}/{created['id']}")
    assert fetched.json() == created

    [entry] = await _audit(created["id"])
    assert (entry.action, entry.entity) == ("create", "admin_user")
    assert entry.after is not None
    assert entry.after["username"] == "[redacted]"
    assert entry.after["display_name"] == "[redacted]"
    assert entry.after["role"] == "region"
    assert TEMPORARY not in json.dumps([entry.before, entry.after])

    await api.login("test.region", TEMPORARY)  # the temporary password works


async def test_an_operator_account_gets_its_operator(api: Api) -> None:
    created = await api.create(
        username="test.operator", role="operator", affiliation_operator_id=api.hanbit
    )
    assert created["affiliation_operator_name"] == "Hanbit Transit"


async def test_an_admin_account_works_in_every_region(api: Api) -> None:
    created = await api.create(username="test.admin", role="admin", region_ids=[])
    assert created["region_ids"] == []
    assert created["default_region_id"] is None


BAD_ACCOUNTS: list[tuple[dict[str, Any], str, str]] = [
    ({"role": "admin"}, "region_ids", "admin_regions"),
    ({"region_ids": []}, "region_ids", "missing"),
    ({"region_ids": ["region-elsewhere"]}, "region_ids", "unknown_region"),
    ({"role": "operator"}, "affiliation_operator_id", "missing"),
    ({"affiliation_operator_id": "operator-x"}, "affiliation_operator_id", "operator_not_allowed"),
    (
        {"role": "operator", "affiliation_operator_id": "operator-x"},
        "affiliation_operator_id",
        "unknown_operator",
    ),
    ({"locale": "fr"}, "locale", "enum"),
    ({"password": "too-short"}, "password", "string_too_short"),
    ({"username": "Upper.Case"}, "username", "string_pattern_mismatch"),
    ({"username": "ab"}, "username", "string_pattern_mismatch"),
    ({"username": "demo.admin"}, "username", "username_taken"),
    ({"display_name": "   "}, "display_name", "string_too_short"),
]


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    BAD_ACCOUNTS,
    ids=[
        "admin-regions",
        "no-region",
        "unknown-region",
        "no-operator",
        "operator-not-allowed",
        "unknown-operator",
        "locale",
        "short-password",
        "upper-case",
        "short-username",
        "taken",
        "blank-name",
    ],
)
async def test_a_bad_account_gets_a_field_error(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    response = await api.send("POST", ACCOUNTS, new_account(api.region, **changes))

    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert {"field": field, "code": code} in [
        {"field": error["field"], "code": error["code"]} for error in errors
    ]
    assert TEMPORARY not in response.text


async def test_an_operator_account_has_exactly_one_region(api: Api) -> None:
    body = new_account(
        api.region,
        role="operator",
        affiliation_operator_id=api.hanbit,
        region_ids=[api.region, "region-elsewhere"],
    )
    response = await api.send("POST", ACCOUNTS, body)
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "one_region"


# ---------------------------------------------------------------- edit


async def test_an_edit_changes_only_the_fields_sent_and_audits_only_changes(api: Api) -> None:
    created = await api.create()
    path = f"{ACCOUNTS}/{created['id']}"

    response = await api.send("PATCH", path, {"display_name": "  Renamed Officer  "})
    assert response.status_code == 200, response.text
    assert response.json()["display_name"] == "Renamed Officer"
    assert response.json()["locale"] == "ko"
    unchanged = await api.send("PATCH", path, {"locale": "ko"})
    assert unchanged.status_code == 200

    entries = await _audit(created["id"])
    assert [entry.action for entry in entries] == ["create", "update"]
    assert entries[1].before == {"display_name": "[redacted]"}
    assert entries[1].after == {"display_name": "[redacted]"}


async def test_an_edit_is_checked_as_a_whole(api: Api) -> None:
    created = await api.create()
    path = f"{ACCOUNTS}/{created['id']}"

    missing = await api.send("PATCH", path, {"role": "operator"})
    assert missing.status_code == 422
    assert missing.json()["errors"][0]["code"] == "missing"
    null_role = await api.send("PATCH", path, {"role": None})
    assert null_role.status_code == 422

    moved = await api.send(
        "PATCH", path, {"role": "operator", "affiliation_operator_id": api.hanbit}
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["affiliation_operator_name"] == "Hanbit Transit"
    [_, update] = await _audit(created["id"])
    assert update.before == {"role": "region", "affiliation_operator_id": None}


async def test_unknown_account_cannot_be_edited(api: Api) -> None:
    response = await api.send("PATCH", f"{ACCOUNTS}/no-such-account", {"locale": "en"})
    assert response.status_code == 404


async def test_nobody_changes_their_own_role(api: Api) -> None:
    me = (await api.http.get(f"{API_V1_PREFIX}/auth/me")).json()["user"]

    response = await api.send("PATCH", f"{ACCOUNTS}/{me['id']}", {"role": "region"})

    assert response.status_code == 409
    assert response.json()["type"] == "urn:orrery:problem:account-conflict"
    # other fields of your own account can change
    renamed = await api.send("PATCH", f"{ACCOUNTS}/{me['id']}", {"display_name": "Admin Two"})
    assert renamed.status_code == 200


async def test_another_admin_can_be_demoted_but_not_the_last_active_one(api: Api) -> None:
    other = await api.create(username="test.admin", role="admin", region_ids=[])
    demoted = await api.send(
        "PATCH", f"{ACCOUNTS}/{other['id']}", {"role": "counselor", "region_ids": [api.region]}
    )
    assert demoted.status_code == 200, demoted.text

    # A region officer allowed to edit accounts (a permission override, FR-USER-03) still
    # cannot take the role from the only active admin left.
    async with get_sessionmaker()() as session:
        session.add(PermissionGrantRow(role="region", module="accounts", actions=["view", "edit"]))
        admin_id = await session.scalar(
            select(AdminUserRow.id).where(AdminUserRow.username == "demo.admin")
        )
        await session.commit()
    await api.login("demo.region")
    last = await api.send(
        "PATCH", f"{ACCOUNTS}/{admin_id}", {"role": "region", "region_ids": [api.region]}
    )
    assert last.status_code == 409


# ---------------------------------------------------------------- activate and deactivate


async def test_deactivating_ends_the_sessions_and_stops_logins(api: Api) -> None:
    created = await api.create()
    path = f"{ACCOUNTS}/{created['id']}"
    token = await _session_of(created["id"])
    assert await _me_with(api, token) == 200

    response = await api.send("POST", f"{path}/deactivate", {})
    again = await api.send("POST", f"{path}/deactivate", {})

    assert response.status_code == again.status_code == 200
    assert response.json()["is_active"] is False
    assert await _me_with(api, token) == 401
    assert await _login_status(api, "test.region", TEMPORARY) == 401
    entries = await _audit(created["id"])
    assert [(e.action, e.before, e.after) for e in entries[1:]] == [
        ("status_change", {"is_active": True}, {"is_active": False})
    ]

    activated = await api.send("POST", f"{path}/activate", {})
    assert activated.json()["is_active"] is True
    assert await _login_status(api, "test.region", TEMPORARY) == 200
    assert [e.action for e in await _audit(created["id"])] == [
        "create",
        "status_change",
        "status_change",
    ]


async def test_nobody_deactivates_themselves_or_the_last_active_admin(api: Api) -> None:
    me = (await api.http.get(f"{API_V1_PREFIX}/auth/me")).json()["user"]
    own = await api.send("POST", f"{ACCOUNTS}/{me['id']}/deactivate", {})
    assert own.status_code == 409
    assert own.json()["type"] == "urn:orrery:problem:account-conflict"

    async with get_sessionmaker()() as session:
        session.add(PermissionGrantRow(role="region", module="accounts", actions=["view", "edit"]))
        await session.commit()
    await api.login("demo.region")
    last = await api.send("POST", f"{ACCOUNTS}/{me['id']}/deactivate", {})
    assert last.status_code == 409


async def test_unknown_account_cannot_be_deactivated(api: Api) -> None:
    response = await api.send("POST", f"{ACCOUNTS}/no-such-account/deactivate", {})
    assert response.status_code == 404


# ---------------------------------------------------------------- password reset


async def test_a_reset_forces_a_change_lifts_the_lock_and_ends_the_sessions(api: Api) -> None:
    created = await api.create()
    async with get_sessionmaker()() as session:
        row = await session.get(AdminUserRow, created["id"])
        assert row is not None
        row.must_change_password = False
        row.locked_until = utcnow().replace(year=2100)
        await session.commit()
    token = await _session_of(created["id"])

    response = await api.send(
        "POST", f"{ACCOUNTS}/{created['id']}/reset-password", {"password": RESET}
    )

    assert response.status_code == 200, response.text
    assert response.json()["must_change_password"] is True
    assert response.json()["is_locked"] is False
    assert RESET not in response.text
    assert await _me_with(api, token) == 401
    assert await _login_status(api, "test.region", TEMPORARY) == 401
    assert await _login_status(api, "test.region", RESET) == 200
    entry = (await _audit(created["id"]))[-1]
    assert (entry.action, entry.before, entry.after) == (
        "password_reset",
        None,
        {"must_change_password": True},
    )


async def test_a_reset_is_not_for_your_own_account_and_needs_a_good_password(api: Api) -> None:
    me = (await api.http.get(f"{API_V1_PREFIX}/auth/me")).json()["user"]
    own = await api.send("POST", f"{ACCOUNTS}/{me['id']}/reset-password", {"password": RESET})
    assert own.status_code == 409

    created = await api.create()
    short = await api.send(
        "POST", f"{ACCOUNTS}/{created['id']}/reset-password", {"password": "too-short"}
    )
    assert short.status_code == 422
    assert short.json()["errors"][0]["code"] == "string_too_short"
    assert "too-short" not in short.text
