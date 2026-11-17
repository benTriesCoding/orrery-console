"""Statistics export: GET /stats/kpis/export (Phase 6.3, FR-STAT-01).

- kpi_rows(): every requirements 6.3 KPI in the region's units (minutes, km or mi, %);
- the endpoint: the same period rules as /stats/kpis, headers and KPI names in the
  request's language, the file name. Permissions are in test_access_matrix.py.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from io import BytesIO
from typing import Any

import httpx
import pytest
from openpyxl import load_workbook

from app.api.v1.stats import KpiRow, kpi_rows
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.schemas.region import Region
from app.schemas.stats import KpiSet
from app.seed import seed_accounts
from tests.factories import api_login

EXPORT = f"{API_V1_PREFIX}/stats/kpis/export"
OCTOBER_1_TO_3 = {"date_from": "2026-10-01", "date_to": "2026-10-03"}


def _region(distance_unit: str = "km") -> Region:
    stamp = datetime(2026, 10, 1, tzinfo=UTC)
    return Region.model_validate(
        {
            "id": "region-test",
            "created_at": stamp,
            "updated_at": stamp,
            "code": "TS",
            "name": {"en": "Test"},
            "country_code": "KR",
            "timezone": "Asia/Seoul",
            "default_locale": "ko",
            "currency": "KRW",
            "distance_unit": distance_unit,
            "phone_country_code": "+82",
            "minor_age_threshold": 19,
            "map_center": {"lat": 36.0, "lng": 127.0},
            "map_zoom": 12,
        }
    )


def _kpis(**values: Any) -> KpiSet:
    base: dict[str, Any] = {
        "region_id": "region-test",
        # 2026-10-01 00:00 to 2026-10-04 00:00 in Seoul: the 1st to the 3rd, both included
        "period_start": datetime(2026, 9, 30, 15, tzinfo=UTC),
        "period_end": datetime(2026, 10, 3, 15, tzinfo=UTC),
        "calls": 120,
        "completed_trips": 90,
        "riders_served": 104,
        "cancellations": 22,
        "no_shows": 5,
        "distance_m": 123_456,
        "avg_wait_s": 431.0,
        "avg_expected_wait_cancelled_s": 600.0,
        "detour_rate_distance_pct": 18.26,
        "detour_rate_time_pct": 31.04,
        "occupancy": 1.237,
        "pooling_ratio": 0.4167,
    }
    return KpiSet.model_validate({**base, **values})


def _by_label(rows: list[KpiRow]) -> dict[str, tuple[Any, str]]:
    return {row.label: (row.value, row.unit) for row in rows}


def test_rows_give_every_kpi_in_the_regions_units() -> None:
    rows = _by_label(kpi_rows(_kpis(), _region()))

    assert list(rows)[:2] == ["kpi.period_start", "kpi.period_end"]
    assert len(rows) == 2 + 12  # the period, then the 12 KPIs of requirements 6.3
    assert rows["kpi.period_start"] == (date(2026, 10, 1), "")
    assert rows["kpi.period_end"] == (date(2026, 10, 3), "")  # the last day included
    assert rows["kpi.calls"] == (120, "unit.calls")
    assert rows["kpi.riders_served"] == (104, "unit.riders")
    assert rows["kpi.distance"] == (123.5, "distance_unit.km")
    assert rows["kpi.avg_wait"] == (7.2, "unit.minutes")  # 431 s
    assert rows["kpi.avg_expected_wait_cancelled"] == (10.0, "unit.minutes")
    assert rows["kpi.detour_rate_distance"] == (18.3, "unit.pct")
    assert rows["kpi.detour_rate_time"] == (31.0, "unit.pct")
    assert rows["kpi.occupancy"] == (1.24, "unit.riders_per_vehicle")
    assert rows["kpi.pooling_ratio"] == (41.7, "unit.pct")  # a ratio, written as %


def test_rows_use_miles_and_leave_missing_values_empty() -> None:
    kpis = _kpis(avg_wait_s=None, occupancy=None, pooling_ratio=None, distance_m=16_093)

    rows = _by_label(kpi_rows(kpis, _region("mi")))

    assert rows["kpi.distance"] == (10.0, "distance_unit.mi")
    assert rows["kpi.avg_wait"][0] is None
    assert rows["kpi.occupancy"][0] is None
    assert rows["kpi.pooling_ratio"][0] is None


# ---------------------------------------------------------------- the endpoint


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            password = get_settings().demo_password_region.get_secret_value()
            await api_login(http, "demo.region", password)
            yield http, dj
    await dispose_engine()


def _sheet(response: httpx.Response) -> list[tuple[Any, ...]]:
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    return [tuple(row) for row in sheet.iter_rows(values_only=True)]


async def test_export_has_the_kpis_of_the_period_in_korean(
    api: tuple[httpx.AsyncClient, str],
) -> None:
    http, dj = api

    response = await http.get(
        EXPORT, params={"region_id": dj, **OCTOBER_1_TO_3}, headers={"Accept-Language": "ko"}
    )
    kpis = await http.get(f"{API_V1_PREFIX}/stats/kpis", params={"region_id": dj, **OCTOBER_1_TO_3})

    assert response.status_code == 200, response.text
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="statistics_DJ_')
    rows = _sheet(response)
    assert rows[0] == ("지표", "값", "단위")
    assert rows[1] == ("시작일", datetime(2026, 10, 1), None)  # Excel stores dates as datetimes
    assert rows[2] == ("종료일", datetime(2026, 10, 3), None)
    assert rows[3] == ("호출", kpis.json()["calls"], "건")
    assert rows[8] == ("운행 거리", round(kpis.json()["distance_m"] / 1000, 1), "km")
    assert [row[0] for row in rows[9:]] == [
        "평균 대기 시간",
        "취소 호출의 예상 대기 시간",
        "우회율(거리)",
        "우회율(시간)",
        "평균 재차 인원",
        "합승률",
    ]


async def test_export_defaults_to_today_in_english(api: tuple[httpx.AsyncClient, str]) -> None:
    http, dj = api

    response = await http.get(EXPORT, params={"region_id": dj}, headers={"Accept-Language": "en"})

    rows = _sheet(response)
    assert rows[0] == ("KPI", "Value", "Unit")
    assert rows[1][0] == "First day" and rows[1][1] == rows[2][1]  # one day: today
    assert rows[14] == ("Pooling ratio", None, "%")  # nothing to compute on a fresh database


async def test_export_rejects_a_period_with_dates(api: tuple[httpx.AsyncClient, str]) -> None:
    http, dj = api

    response = await http.get(EXPORT, params={"region_id": dj, "period": "week", **OCTOBER_1_TO_3})

    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "period_conflict"
