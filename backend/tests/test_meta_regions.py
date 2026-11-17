"""GET /meta/config, GET /regions and PATCH /auth/me/preferences.

Requirements 7.2, FR-SHELL-03/04.
"""

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER
from app.core.config import get_settings
from app.core.db import new_id
from app.providers.mock.models import RegionRow
from app.providers.mock.refs import region_id_by_code
from app.store.models import AdminUserRow
from tests.factories import api_login, create_user

PREFERENCES = "/api/v1/auth/me/preferences"


async def _dj(db: AsyncSession) -> str:
    region_id = await region_id_by_code(db, "DJ")
    assert region_id is not None
    return region_id


async def _second_region(db: AsyncSession) -> str:
    """A second, invented region, so scoping has something to hide."""
    region = RegionRow(
        id=new_id(),
        code="T2",
        name={"en": "Test Region Two"},
        country_code="KR",
        timezone="Asia/Seoul",
        default_locale="en",
        currency="KRW",
        distance_unit="km",
        phone_country_code="+82",
        minor_age_threshold=19,
        map_center={"lat": 36.0, "lng": 127.0},
        map_zoom=12,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.add(region)
    await db.commit()
    return region.id


# ---------------------------------------------------------------- /meta/config


async def test_meta_config_is_public_and_comes_from_settings(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/meta/config")

    assert response.status_code == 200
    body = response.json()
    settings = get_settings()
    assert body["brand"] == {
        "name": settings.brand_name,
        "logo_url": settings.brand_logo_url or None,
        "primary_color": settings.brand_primary_color,
    }
    assert body["locales"] == {"supported": ["en", "ko"], "default": settings.default_locale}
    assert body["map"]["tile_url"] == settings.map_tile_url
    assert body["provider"]["name"] == "mock"
    assert body["provider"]["capabilities"]["live_stream"] is True


async def test_meta_config_follows_brand_settings(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRAND_NAME", "Another Brand")
    monkeypatch.setenv("BRAND_PRIMARY_COLOR", "#123ABC")
    get_settings.cache_clear()

    body = (await client.get("/api/v1/meta/config")).json()

    assert body["brand"]["name"] == "Another Brand"
    assert body["brand"]["primary_color"] == "#123ABC"


async def test_meta_config_reveals_no_secrets(client: httpx.AsyncClient) -> None:
    text = (await client.get("/api/v1/meta/config")).text
    settings = get_settings()

    assert settings.secret_key.get_secret_value() not in text
    assert settings.demo_password_admin.get_secret_value() not in text
    assert "database" not in text.lower()


# ---------------------------------------------------------------- /regions


async def test_regions_needs_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/regions")).status_code == 401


async def test_admin_sees_every_region_others_only_their_own(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient
) -> None:
    dj = await _dj(db)
    lv = await region_id_by_code(db, "LV")  # the second demo region
    t2 = await _second_region(db)
    await create_user(db, username="admin.user", role="admin")
    await create_user(db, username="region.user", role="region", region_ids=[dj])

    await api_login(client, "admin.user")
    as_admin = (await client.get("/api/v1/regions")).json()
    await api_login(client, "region.user")
    as_region = (await client.get("/api/v1/regions")).json()

    assert sorted(r["id"] for r in as_admin) == sorted([dj, lv, t2])
    assert [r["id"] for r in as_region] == [dj]
    assert as_region[0]["code"] == "DJ"
    assert as_region[0]["timezone"] == "Asia/Seoul"


# ---------------------------------------------------------------- preferences


async def test_change_language_and_default_region(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient
) -> None:
    dj = await _dj(db)
    await create_user(db, username="region.user", role="region", region_ids=[dj])
    csrf = await api_login(client, "region.user")

    response = await client.patch(
        PREFERENCES, json={"locale": "ko", "default_region_id": dj}, headers={CSRF_HEADER: csrf}
    )

    assert response.status_code == 200
    assert response.json()["user"]["locale"] == "ko"
    assert response.json()["user"]["default_region_id"] == dj
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["user"]["locale"] == "ko"  # stored, not just echoed


async def test_omitted_fields_stay_unchanged(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient
) -> None:
    dj = await _dj(db)
    await create_user(
        db, username="region.user", role="region", region_ids=[dj], default_region_id=dj
    )
    csrf = await api_login(client, "region.user")

    response = await client.patch(PREFERENCES, json={}, headers={CSRF_HEADER: csrf})

    assert response.status_code == 200
    assert response.json()["user"]["default_region_id"] == dj
    assert response.json()["user"]["locale"] == "en"


async def test_a_region_you_may_not_use_looks_like_an_unknown_one(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient
) -> None:
    dj = await _dj(db)
    t2 = await _second_region(db)
    await create_user(db, username="region.user", role="region", region_ids=[dj])
    csrf = await api_login(client, "region.user")

    not_mine = await client.patch(
        PREFERENCES, json={"default_region_id": t2}, headers={CSRF_HEADER: csrf}
    )
    missing = await client.patch(
        PREFERENCES, json={"default_region_id": "no-such-region"}, headers={CSRF_HEADER: csrf}
    )

    for response in (not_mine, missing):
        assert response.status_code == 422
        assert response.json()["errors"] == [
            {"field": "default_region_id", "message": "Unknown region", "code": "unknown_region"}
        ]


async def test_admin_may_pick_any_existing_region(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient
) -> None:
    t2 = await _second_region(db)
    await create_user(db, username="admin.user", role="admin")
    csrf = await api_login(client, "admin.user")

    ok = await client.patch(
        PREFERENCES, json={"default_region_id": t2}, headers={CSRF_HEADER: csrf}
    )
    missing = await client.patch(
        PREFERENCES, json={"default_region_id": "no-such-region"}, headers={CSRF_HEADER: csrf}
    )

    assert ok.status_code == 200
    assert missing.status_code == 422


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"locale": "fr"}, "locale"),
        ({"locale": "not a locale"}, "locale"),
        ({"theme": "x"}, "theme"),
    ],
)
async def test_invalid_preferences_are_rejected(
    db: AsyncSession, client: httpx.AsyncClient, body: dict[str, str], field: str
) -> None:
    await create_user(db, username="region.user", role="region")
    csrf = await api_login(client, "region.user")

    response = await client.patch(PREFERENCES, json=body, headers={CSRF_HEADER: csrf})

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == field


async def test_preferences_need_login_and_csrf(db: AsyncSession, client: httpx.AsyncClient) -> None:
    assert (await client.patch(PREFERENCES, json={"locale": "ko"})).status_code == 401

    await create_user(db, username="region.user", role="region")
    await api_login(client, "region.user")
    response = await client.patch(PREFERENCES, json={"locale": "ko"})

    assert response.status_code == 403
    user = await db.scalar(select(AdminUserRow).where(AdminUserRow.username == "region.user"))
    assert user is not None
    await db.refresh(user)
    assert user.locale == "en"
