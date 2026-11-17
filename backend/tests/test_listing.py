"""Shared list parameters (app/api/listing.py, Phase 5.1): typed filters and region-local dates.

Paging, sorting and search are covered through GET /stops in test_network_api.py; the
date-range checks of GET /stats/kpis in test_kpis.py. Here a test-only route uses every
piece the Phase 5 list endpoints use.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from fastapi import APIRouter, Depends

from app.api.deps import require_permission
from app.api.listing import (
    DateRange,
    current_region,
    date_range_params,
    list_params,
    with_filters,
    with_period,
)
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.permissions import Action, CurrentUser, Module
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.schemas.enums import VehicleStatus
from app.schemas.query import Query
from app.schemas.region import Region
from app.seed import seed_accounts
from tests.factories import api_login

probe = APIRouter(prefix="/probe")


@probe.get("/list")
async def probe_list(
    status: VehicleStatus | None = None,
    vehicle_id: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    region: Region = Depends(current_region),
    query: Query = Depends(list_params(sort_fields=("name",), q_fields=("name",))),
    dates: DateRange = Depends(date_range_params),
) -> dict[str, Any]:
    final = with_period(with_filters(query, status=status, vehicle_id=vehicle_id), dates, region)
    return final.model_dump(mode="json", include={"filters", "period_start", "period_end"})


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None
    app = create_app()
    app.include_router(probe, prefix=API_V1_PREFIX)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            password = get_settings().demo_password_region.get_secret_value()
            await api_login(http, "demo.region", password)
            yield http, dj
    await dispose_engine()


def test_with_filters_keeps_set_values_as_plain_strings() -> None:
    query = with_filters(
        Query(filters={"kept": "yes"}),
        status=VehicleStatus.MAINTENANCE,
        statuses=[VehicleStatus.ACTIVE, "inactive"],
        vehicle_id="v1",
        empty="",
        missing=None,
        none_of=[],
    )

    assert query.filters == {
        "kept": "yes",
        "status": "maintenance",
        "statuses": ["active", "inactive"],
        "vehicle_id": "v1",
    }


def test_with_period_turns_region_dates_into_utc() -> None:
    seoul = Region.model_validate(
        {
            "id": "r",
            "created_at": "2026-10-01T00:00:00Z",
            "updated_at": "2026-10-01T00:00:00Z",
            "code": "DJ",
            "name": {"en": "Demo"},
            "country_code": "KR",
            "timezone": "Asia/Seoul",
            "default_locale": "ko",
            "currency": "KRW",
            "distance_unit": "km",
            "phone_country_code": "+82",
            "minor_age_threshold": 19,
            "map_center": {"lat": 36.0, "lng": 127.0},
            "map_zoom": 12,
        }
    )
    dates = DateRange(date(2026, 10, 1), date(2026, 10, 3))

    ranged = with_period(Query(), dates, seoul)
    unchanged = with_period(Query(), DateRange(), seoul)

    assert ranged.period_start == datetime(2026, 9, 30, 15, 0, tzinfo=UTC)
    assert ranged.period_end == datetime(2026, 10, 3, 15, 0, tzinfo=UTC)  # 3 Oct included
    assert unchanged.period_start is None and unchanged.period_end is None


async def test_filters_and_dates_reach_the_query(api: tuple[httpx.AsyncClient, str]) -> None:
    http, dj = api
    url = f"{API_V1_PREFIX}/probe/list"

    ranged = await http.get(
        url,
        params={
            "region_id": dj,
            "status": "maintenance",
            "date_from": "2026-10-09",
            "date_to": "2026-10-09",
        },
    )
    plain = await http.get(url, params={"region_id": dj})
    elsewhere = await http.get(url, params={"region_id": "no-such-region"})

    assert ranged.status_code == 200, ranged.text
    assert ranged.json() == {
        "filters": {"status": "maintenance"},
        "period_start": "2026-10-08T15:00:00Z",
        "period_end": "2026-10-09T15:00:00Z",
    }
    assert plain.json() == {"filters": {}, "period_start": None, "period_end": None}
    assert elsewhere.status_code == 404


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"date_from": "2026-10-01"}, "date_to", "missing"),
        ({"date_to": "2026-10-01"}, "date_from", "missing"),
        ({"date_from": "2026-10-03", "date_to": "2026-10-01"}, "date_to", "invalid_range"),
        ({"date_from": "2025-01-01", "date_to": "2026-01-02"}, "date_to", "invalid_range"),
        (
            {"date_from": "2026-13-01", "date_to": "2026-10-01"},
            "date_from",
            "date_from_datetime_parsing",
        ),
        ({"status": "parked"}, "status", "enum"),
    ],
)
async def test_bad_filters_and_dates_are_422(
    api: tuple[httpx.AsyncClient, str], params: dict[str, str], field: str, code: str
) -> None:
    http, dj = api

    response = await http.get(f"{API_V1_PREFIX}/probe/list", params={"region_id": dj, **params})

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert (error["field"], error["code"]) == (field, code)
