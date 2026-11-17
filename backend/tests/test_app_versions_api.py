"""App versions over HTTP (Phase 10.4, FR-APP-04).

Permissions per role are in test_access_matrix.py. Here: registering a version (who, when,
audit), the code rules (higher than every earlier code of the app and platform, the
minimum not above it), the https download link, the list with its filters and order, the
current version of each app and platform, versions of another region looking missing, and
the demo versions being seeded once.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.seed import read_versions_seed, seed_accounts, seed_versions
from app.store.models import AuditLogRow
from tests.factories import api_login

VERSIONS = f"{API_V1_PREFIX}/app-versions"


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    csrf: str = ""

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def post(self, **changes: Any) -> httpx.Response:
        body = {
            "app": "rider",
            "platform": "android",
            "version_name": "1.0.0",
            "version_code": 100,
            "min_required_code": 100,
            "download_url": "https://example.com/rider.apk",
            **changes,
        }
        return await self.http.post(
            VERSIONS,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )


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
            password = get_settings().demo_password_admin.get_secret_value()
            api = Api(http, dj)
            api.csrf = await api_login(http, "demo.admin", password)
            yield api
    await dispose_engine()


def codes(response: httpx.Response) -> set[tuple[str, str]]:
    assert response.status_code == 422, response.text
    return {(error["field"], error["code"]) for error in response.json()["errors"]}


async def test_a_version_is_registered_with_who_and_when(api: Api) -> None:
    response = await api.post(release_notes="  First release.  ")

    assert response.status_code == 201, response.text
    version = response.json()
    assert (version["app"], version["platform"], version["version_code"]) == (
        "rider",
        "android",
        100,
    )
    assert version["release_notes"] == "First release."
    assert version["released_at"] is not None
    assert version["created_by_name"] is not None
    assert (await api.get(f"{VERSIONS}/{version['id']}")).json() == version
    async with get_sessionmaker()() as session:
        entry = await session.scalar(
            select(AuditLogRow).where(AuditLogRow.entity_id == version["id"])
        )
    assert entry is not None
    assert (entry.action, entry.entity) == ("create", "app_version")
    assert entry.after is not None and entry.after["release_notes"] == "[redacted]"


async def test_a_new_code_must_be_higher_than_every_earlier_one_of_its_app(api: Api) -> None:
    await api.post(version_code=110, min_required_code=100)

    same = await api.post(version_code=110, min_required_code=100)
    lower = await api.post(version_code=105, min_required_code=100)
    other_platform = await api.post(platform="ios", version_code=105, min_required_code=100)
    other_app = await api.post(app="driver", version_code=1, min_required_code=1)
    higher = await api.post(version_name="1.2.0", version_code=120, min_required_code=110)

    assert codes(same) == codes(lower) == {("version_code", "version_code_not_higher")}
    assert lower.json()["errors"][0]["params"] == {"latest": 110}
    assert other_platform.status_code == other_app.status_code == higher.status_code == 201


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"min_required_code": 101}, "min_required_code", "min_above_version"),
        ({"download_url": "http://example.com/a.apk"}, "download_url", "https_url"),
        ({"download_url": "javascript:alert(1)"}, "download_url", "https_url"),
        ({"version_name": "1 0"}, "version_name", "string_pattern_mismatch"),
        ({"version_name": ""}, "version_name", "string_too_short"),
        ({"version_code": 0}, "version_code", "greater_than_equal"),
        ({"version_code": 2_100_000_001}, "version_code", "less_than_equal"),
        ({"platform": "web"}, "platform", "enum"),
        ({"release_notes": "x" * 2001}, "release_notes", "string_too_long"),
        ({"version_id": "x"}, "version_id", "extra_forbidden"),
    ],
)
async def test_invalid_versions_get_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    assert (field, code) in codes(await api.post(**changes))


async def test_the_list_filters_and_the_current_version_of_each_app(api: Api) -> None:
    await api.post(version_code=100)
    await api.post(version_name="1.1.0", version_code=110, min_required_code=100)
    await api.post(platform="ios", version_code=100)
    await api.post(app="driver", version_name="2.0.0", version_code=200, min_required_code=150)

    every = await api.get(VERSIONS)
    android = await api.get(VERSIONS, app="rider", platform="android")
    by_code = await api.get(VERSIONS, sort="version_code:asc")
    found = await api.get(VERSIONS, q="2.0", q_field="version_name")
    current = await api.get(f"{VERSIONS}/current")

    assert [item["version_name"] for item in every.json()["items"]] == [
        "2.0.0",
        "1.0.0",
        "1.1.0",
        "1.0.0",
    ]  # newest registration first
    assert [item["version_code"] for item in android.json()["items"]] == [110, 100]
    assert [item["version_code"] for item in by_code.json()["items"]] == [100, 100, 110, 200]
    assert found.json()["total"] == 1
    assert [(item["app"], item["platform"], item["version_code"]) for item in current.json()] == [
        ("rider", "android", 110),
        ("rider", "ios", 100),
        ("driver", "android", 200),
    ]


async def test_a_version_of_another_region_looks_missing(api: Api) -> None:
    version = (await api.post()).json()

    response = await api.http.get(
        f"{VERSIONS}/{version['id']}", params={"region_id": "no-such-region"}
    )
    missing = await api.get(f"{VERSIONS}/no-such-version")

    assert response.status_code == missing.status_code == 404


async def test_demo_versions_are_seeded_once(api: Api) -> None:
    folder = get_settings().seed_dir / "daejeon-demo"
    versions = read_versions_seed(folder)

    async with get_sessionmaker()() as session:
        first = await seed_versions(session, folder, "DJ")
        await session.commit()
    async with get_sessionmaker()() as session:
        second = await seed_versions(session, folder, "DJ")
        await session.commit()

    assert (first, second) == ((len(versions), 0), (0, len(versions)))
    current = (await api.get(f"{VERSIONS}/current")).json()
    assert {(item["app"], item["platform"]) for item in current} >= {("rider", "android")}
