"""Statistics charts (Phase 9.3, FR-STAT-04/05) and GET /stats/charts.

- exact counts for a small, hand-made set of calls and trips (the KPI tests' data, plus an
  open call), by outcome, pooled or solo, by hour and by day in the region's time zone;
- an operator's own fleet only;
- the endpoint, and the operator filter of the charts, the KPIs and the export.
Permissions per role are in test_access_matrix.py.
"""

from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.kpis import compute_charts
from app.providers.mock.models import OperatorRow, TripCallRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.schemas.query import RegionScope
from app.seed import seed_accounts
from tests.factories import api_login
from tests.test_kpis import DAY, MONDAY, _call, _demo, _trip, at

CHARTS = f"{API_V1_PREFIX}/stats/charts"


async def test_charts_count_the_calls_of_the_period(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        demo = await _demo(session)
        c1 = _call(demo, "completed", at(9), picked_up_at=at(9, 5), dropped_off_at=at(9, 20))
        c2 = _call(demo, "completed", at(10), picked_up_at=at(10, 10), dropped_off_at=at(10, 30))
        sunday = _call(
            demo, "completed", at(9) - DAY, picked_up_at=at(9) - DAY, dropped_off_at=at(9, 9) - DAY
        )
        calls = [
            c1,
            c2,
            sunday,
            _call(demo, "cancelled_rider", at(11)),
            _call(demo, "cancelled_system", at(12)),
            _call(demo, "no_show", at(13)),
            _call(demo, "assigned", at(13, 30)),
            _call(demo, "completed", at(9) + DAY),  # Tuesday: outside the period
        ]
        t1 = _trip(demo, at(9, 5), at(9, 20), "DJ1", "DJ2", 1000)
        t2 = _trip(demo, at(10, 10), at(10, 30), "DJ1", "DJ2", 1000)
        session.add_all([*calls, t1, t2])
        await session.flush()
        session.add_all(
            [
                TripCallRow(trip_id=t1.id, call_id=c1.id),
                TripCallRow(trip_id=t2.id, call_id=c2.id),
                TripCallRow(trip_id=t2.id, call_id=sunday.id),  # c2 and sunday shared t2
            ]
        )
        await session.commit()

        scope = RegionScope(region_ids=frozenset({demo.region.id}))
        charts = await compute_charts(session, demo.region, scope, MONDAY - DAY, MONDAY + DAY)

    assert (charts.region_id, charts.period_start, charts.period_end) == (
        demo.region.id,
        MONDAY - DAY,
        MONDAY + DAY,
    )
    assert [(item.outcome, item.calls) for item in charts.outcomes] == [
        ("completed", 3),
        ("cancelled_rider", 1),
        ("cancelled_system", 1),
        ("no_show", 1),
        ("open", 1),
    ]
    assert (charts.pooled, charts.solo) == (2, 1)
    hours = {item.hour: item.calls for item in charts.by_hour if item.calls}
    assert len(charts.by_hour) == 24
    assert hours == {9: 2, 10: 1, 11: 1, 12: 1, 13: 2}  # Seoul hours, not UTC
    assert [(str(item.day), item.calls, item.completed) for item in charts.daily] == [
        ("2026-10-04", 1, 1),
        ("2026-10-05", 6, 2),
    ]


async def test_charts_of_another_operator_are_empty_but_complete(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        demo = await _demo(session)
        session.add(_call(demo, "completed", at(9), picked_up_at=at(9, 5), dropped_off_at=at(9, 9)))
        other = OperatorRow(
            region_id=demo.region.id,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.commit()

        def scope(operator_id: str) -> RegionScope:
            return RegionScope(region_ids=frozenset({demo.region.id}), operator_id=operator_id)

        own = await compute_charts(
            session, demo.region, scope(demo.operator.id), MONDAY, MONDAY + DAY
        )
        foreign = await compute_charts(session, demo.region, scope(other.id), MONDAY, MONDAY + DAY)

    assert own.outcomes[0].calls == 1 and own.solo == 1
    assert sum(item.calls for item in foreign.outcomes) == 0
    assert (foreign.pooled, foreign.solo) == (0, 0)
    assert len(foreign.by_hour) == 24 and len(foreign.daily) == 1


# ---------------------------------------------------------------- the endpoints


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[tuple[httpx.AsyncClient, str, str]]:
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
            yield http, dj, hanbit
    await dispose_engine()


async def _login(http: httpx.AsyncClient, role: str) -> None:
    password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
    await api_login(http, f"demo.{role}", password)


async def test_the_endpoint_gives_every_hour_outcome_and_day(
    api: tuple[httpx.AsyncClient, str, str],
) -> None:
    http, dj, _ = api
    await _login(http, "region")

    response = await http.get(
        CHARTS, params={"region_id": dj, "date_from": "2026-10-01", "date_to": "2026-10-03"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["outcome"] for item in body["outcomes"]] == [
        "completed",
        "cancelled_rider",
        "cancelled_system",
        "no_show",
        "open",
    ]
    assert [item["hour"] for item in body["by_hour"]] == list(range(24))
    assert [item["day"] for item in body["daily"]] == ["2026-10-01", "2026-10-02", "2026-10-03"]
    assert body["period_start"].startswith("2026-09-30T15:00:00")


@pytest.mark.parametrize(
    ("role", "path", "operator", "expected"),
    [
        ("admin", CHARTS, "own", 200),
        ("admin", CHARTS, "unknown", 404),
        ("region", f"{API_V1_PREFIX}/stats/kpis", "own", 200),
        ("region", f"{API_V1_PREFIX}/stats/kpis/export", "own", 200),
        ("region", f"{API_V1_PREFIX}/stats/kpis", "unknown", 404),
        ("operator", CHARTS, "own", 200),
        ("operator", CHARTS, "unknown", 404),
        ("counselor", f"{API_V1_PREFIX}/stats/kpis", "own", 200),
    ],
    ids=[
        "admin-own",
        "admin-unknown",
        "region-kpis",
        "region-export",
        "region-unknown",
        "operator-own",
        "operator-other",
        "counselor-kpis",
    ],
)
async def test_the_operator_filter(
    api: tuple[httpx.AsyncClient, str, str], role: str, path: str, operator: str, expected: int
) -> None:
    http, dj, hanbit = api
    await _login(http, role)
    operator_id = hanbit if operator == "own" else "no-such-operator"

    response = await http.get(path, params={"region_id": dj, "operator_id": operator_id})

    assert response.status_code == expected, response.text
    if expected == 404:
        assert response.json()["detail"] == "operator not found"


async def test_one_operators_figures_are_part_of_the_whole(
    api: tuple[httpx.AsyncClient, str, str],
) -> None:
    http, dj, hanbit = api
    await _login(http, "admin")
    params = {"region_id": dj, "period": "month"}

    whole = (await http.get(CHARTS, params=params)).json()
    own = (await http.get(CHARTS, params={**params, "operator_id": hanbit})).json()
    kpis = await http.get(f"{API_V1_PREFIX}/stats/kpis", params={**params, "operator_id": hanbit})

    def total(body: dict[str, list[dict[str, int]]]) -> int:
        return sum(item["calls"] for item in body["outcomes"])

    assert total(own) <= total(whole)
    assert kpis.json()["calls"] == total(own)
