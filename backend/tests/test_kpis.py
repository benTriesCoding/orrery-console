"""KPIs (Phase 4.9, requirements 6.3) and GET /stats/kpis.

- period maths in the region's calendar (pure functions);
- exact KPI values for a small, hand-made set of calls and trips;
- the endpoint: named periods, date ranges, validation, operator scope;
- plausible values on one simulated day.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker, new_id
from app.core.periods import PeriodName, date_range, local_midnight, named_period
from app.main import create_app
from app.providers.mock.kpis import _direct_distance, compute_kpis
from app.providers.mock.models import (
    CallRow,
    OperatorRow,
    PassengerRow,
    RegionRow,
    StopRow,
    TripCallRow,
    TripRow,
    VehicleRow,
)
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.schemas.query import RegionScope
from app.seed import seed_accounts
from simulator.geo import LatLng, distance_m
from simulator.roads import RoadRouter, load_roads
from tests.factories import api_login

REPO_ROOT = Path(__file__).resolve().parents[2]
SEOUL = "Asia/Seoul"
MONDAY = local_midnight(date(2026, 10, 5), SEOUL)  # Monday 2026-10-05 00:00 in Seoul
DAY = timedelta(days=1)


def at(hour: int, minute: int = 0) -> datetime:
    return MONDAY + timedelta(hours=hour, minutes=minute)


# ---------------------------------------------------------------- periods


def test_named_periods_follow_the_regions_calendar() -> None:
    wednesday_noon = local_midnight(date(2026, 10, 7), SEOUL) + timedelta(hours=12)

    today = named_period(PeriodName.TODAY, wednesday_noon, SEOUL, first_day_of_week=6)
    week = named_period(PeriodName.WEEK, wednesday_noon, SEOUL, first_day_of_week=6)
    monday_week = named_period(PeriodName.WEEK, wednesday_noon, SEOUL, first_day_of_week=0)
    month = named_period(PeriodName.MONTH, wednesday_noon, SEOUL, first_day_of_week=6)

    assert today == (
        local_midnight(date(2026, 10, 7), SEOUL),
        local_midnight(date(2026, 10, 8), SEOUL),
    )
    assert week == (
        local_midnight(date(2026, 10, 4), SEOUL),
        local_midnight(date(2026, 10, 11), SEOUL),
    )
    assert monday_week[0] == local_midnight(date(2026, 10, 5), SEOUL)
    assert month == (
        local_midnight(date(2026, 10, 1), SEOUL),
        local_midnight(date(2026, 11, 1), SEOUL),
    )
    assert today[0] == datetime(2026, 10, 6, 15, 0, tzinfo=UTC)  # midnight in Seoul is 15:00 UTC


def test_today_uses_the_regions_date_not_utc() -> None:
    late_utc = datetime(2026, 10, 5, 16, 0, tzinfo=UTC)  # already Tuesday 01:00 in Seoul

    start, _ = named_period(PeriodName.TODAY, late_utc, SEOUL, first_day_of_week=6)

    assert start == local_midnight(date(2026, 10, 6), SEOUL)


def test_date_ranges_include_both_days_and_are_limited() -> None:
    assert date_range(date(2026, 10, 1), date(2026, 10, 3), SEOUL) == (
        local_midnight(date(2026, 10, 1), SEOUL),
        local_midnight(date(2026, 10, 4), SEOUL),
    )
    with pytest.raises(ValueError):
        date_range(date(2026, 10, 3), date(2026, 10, 1), SEOUL)
    assert date_range(date(2025, 1, 1), date(2026, 1, 1), SEOUL)  # 366 days: the maximum
    with pytest.raises(ValueError):
        date_range(date(2025, 1, 1), date(2026, 1, 2), SEOUL)  # 367 days


# ---------------------------------------------------------------- exact values


@dataclass
class Demo:
    region: RegionRow
    stops: dict[str, StopRow]
    vehicle: VehicleRow
    operator: OperatorRow
    passenger: PassengerRow


async def _demo(session: AsyncSession) -> Demo:
    region = await session.scalar(select(RegionRow).where(RegionRow.code == "DJ"))
    assert region is not None
    stops = {row.code: row for row in await session.scalars(select(StopRow))}
    vehicle = await session.scalar(select(VehicleRow).where(VehicleRow.display_name == "DJ01"))
    passenger = await session.scalar(select(PassengerRow).limit(1))
    assert vehicle is not None and passenger is not None
    operator = await session.get(OperatorRow, vehicle.operator_id)
    assert operator is not None
    return Demo(region, stops, vehicle, operator, passenger)


def _call(demo: Demo, status: str, requested: datetime, **values: object) -> CallRow:
    fields: dict[str, object] = {
        "id": new_id(),
        "region_id": demo.region.id,
        "passenger_id": demo.passenger.id,
        "booking_type": "on_demand",
        "channel": "app",
        "requested_at": requested,
        "pickup_stop_id": demo.stops["DJ1"].id,
        "dropoff_stop_id": demo.stops["DJ2"].id,
        "party_size": 1,
        "status": status,
        "vehicle_id": demo.vehicle.id,
        **values,
    }
    return CallRow(**fields)


def _trip(demo: Demo, start: datetime, end: datetime, frm: str, to: str, meters: int) -> TripRow:
    return TripRow(
        id=new_id(),
        region_id=demo.region.id,
        vehicle_id=demo.vehicle.id,
        operator_id=demo.operator.id,
        from_stop_id=demo.stops[frm].id,
        to_stop_id=demo.stops[to].id,
        started_at=start,
        ended_at=end,
        distance_m=meters,
    )


async def test_kpis_match_the_requirements_definitions(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        demo = await _demo(session)
        dj1, dj2 = demo.stops["DJ1"], demo.stops["DJ2"]
        # The direct path is the road path where the region has roads (D-191).
        roads = load_roads(REPO_ROOT / "seed" / "daejeon-demo")
        assert roads is not None
        leg = RoadRouter(roads).leg(LatLng(dj1.lat, dj1.lng), LatLng(dj2.lat, dj2.lng))
        direct = leg.distance_m
        first_leg, second_leg = 600, 900  # c2 rides 1.5 km via DJ3 instead of the direct way

        c1 = _call(
            demo, "completed", at(9), party_size=2, picked_up_at=at(9, 5), dropped_off_at=at(9, 20)
        )
        c2 = _call(demo, "completed", at(10), picked_up_at=at(10, 10), dropped_off_at=at(10, 30))
        c3 = _call(demo, "cancelled_rider", at(11), est_wait_s=300)
        c4 = _call(demo, "cancelled_system", at(12))
        c5 = _call(demo, "no_show", at(13))
        sunday = _call(
            demo, "completed", at(9) - DAY, picked_up_at=at(9) - DAY, dropped_off_at=at(9, 10) - DAY
        )
        t1 = _trip(demo, at(9, 5), at(9, 20), "DJ1", "DJ2", round(direct))
        t2 = _trip(demo, at(10, 10), at(10, 20), "DJ1", "DJ3", first_leg)
        t3 = _trip(demo, at(10, 20), at(10, 30), "DJ3", "DJ2", second_leg)
        t0 = _trip(demo, at(9) - DAY, at(9, 10) - DAY, "DJ1", "DJ2", 5000)  # Sunday: outside
        session.add_all([c1, c2, c3, c4, c5, sunday, t1, t2, t3, t0])
        await session.flush()
        session.add_all(
            [
                TripCallRow(trip_id=t1.id, call_id=c1.id),
                TripCallRow(trip_id=t2.id, call_id=c2.id),
                TripCallRow(trip_id=t2.id, call_id=sunday.id),  # c2 shared this leg
                TripCallRow(trip_id=t3.id, call_id=c2.id),
                TripCallRow(trip_id=t0.id, call_id=sunday.id),
            ]
        )
        await session.commit()

        scope = RegionScope(region_ids=frozenset({demo.region.id}))
        kpis = await compute_kpis(
            session, demo.region, scope, MONDAY, MONDAY + DAY, now=MONDAY + 2 * DAY
        )

    assert (kpis.calls, kpis.completed_trips, kpis.riders_served) == (5, 2, 3)
    assert (kpis.cancellations, kpis.no_shows) == (2, 1)
    assert kpis.distance_m == round(direct) + first_leg + second_leg
    assert kpis.avg_wait_s == 450  # (5 min + 10 min) / 2
    assert kpis.avg_expected_wait_cancelled_s == 300  # c4 had no estimate
    c2_detour = (first_leg + second_leg) / direct - 1
    assert kpis.detour_rate_distance_pct == pytest.approx(c2_detour / 2 * 100, abs=0.1)
    assert kpis.detour_rate_time_pct == pytest.approx(c2_detour / 2 * 100, abs=0.2)
    assert kpis.pooling_ratio == 0.5
    # 2 riders x 15 min + 1 rider x 20 min = 50 rider-minutes; six vehicles x 13.5 h on Monday
    assert kpis.occupancy == pytest.approx((50 / 60) / (6 * 13.5), abs=1e-4)


async def test_operators_get_kpis_of_their_own_fleet_only(seeded_database: str) -> None:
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

        own = await compute_kpis(
            session, demo.region, scope(demo.operator.id), MONDAY, MONDAY + DAY, now=MONDAY + DAY
        )
        foreign = await compute_kpis(
            session, demo.region, scope(other.id), MONDAY, MONDAY + DAY, now=MONDAY + DAY
        )

    assert own.calls == 1 and own.occupancy is not None
    assert foreign.calls == 0 and foreign.distance_m == 0
    assert (
        foreign.avg_wait_s is None and foreign.pooling_ratio is None and foreign.occupancy is None
    )


async def test_service_hours_count_only_up_to_now(seeded_database: str) -> None:
    async with get_sessionmaker()() as session:
        demo = await _demo(session)
        scope = RegionScope(region_ids=frozenset({demo.region.id}))
        session.add(
            _call(demo, "completed", at(7), picked_up_at=at(7, 0), dropped_off_at=at(7, 30))
        )
        await session.commit()

        morning = await compute_kpis(session, demo.region, scope, MONDAY, MONDAY + DAY, now=at(8))
        whole_day = await compute_kpis(
            session, demo.region, scope, MONDAY, MONDAY + DAY, now=at(23)
        )

    # 06:30-08:00 = 1.5 service hours per vehicle so far, 13.5 for the whole day
    assert morning.occupancy == pytest.approx(0.5 / (6 * 1.5), abs=1e-4)
    assert whole_day.occupancy == pytest.approx(0.5 / (6 * 13.5), abs=1e-4)


async def test_plausible_values_on_a_simulated_day(seeded_database: str) -> None:
    sim = SimulationRuntime(get_sessionmaker(), seed=42, speed=1, start=at(23), backfill_days=1)
    await sim.load()
    await sim.backfill()  # Sunday 00:00 to Monday 23:00

    async with get_sessionmaker()() as session:
        region = await session.scalar(select(RegionRow).where(RegionRow.code == "DJ"))
        assert region is not None
        scope = RegionScope(region_ids=frozenset({region.id}))
        kpis = await compute_kpis(session, region, scope, MONDAY, MONDAY + DAY, now=at(23))

    assert 230 <= kpis.calls <= 340  # a weekday at the region's own 300 (demand.json, D-195)
    assert kpis.completed_trips >= 0.65 * kpis.calls
    assert kpis.riders_served > kpis.completed_trips  # some parties of 2 or 3
    assert 300_000 <= kpis.distance_m <= 1_600_000
    assert kpis.avg_wait_s is not None and 60 <= kpis.avg_wait_s <= 900
    assert kpis.detour_rate_distance_pct is not None and 0 <= kpis.detour_rate_distance_pct <= 50
    assert kpis.occupancy is not None and 0 < kpis.occupancy < 2
    assert kpis.pooling_ratio is not None and 0 <= kpis.pooling_ratio <= 1


# ---------------------------------------------------------------- GET /stats/kpis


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
            yield http, dj
    await dispose_engine()


async def _login(http: httpx.AsyncClient, role: str) -> None:
    password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
    await api_login(http, f"demo.{role}", password)


async def test_endpoint_defaults_to_today_and_accepts_periods_and_ranges(
    api: tuple[httpx.AsyncClient, str],
) -> None:
    http, dj = api
    await _login(http, "counselor")  # no statistics.view, but dashboard.view (D-042)
    url = f"{API_V1_PREFIX}/stats/kpis"

    today = await http.get(url, params={"region_id": dj})
    month = await http.get(url, params={"region_id": dj, "period": "month"})
    ranged = await http.get(
        url, params={"region_id": dj, "date_from": "2026-10-01", "date_to": "2026-10-03"}
    )

    assert today.status_code == month.status_code == ranged.status_code == 200
    now_local = datetime.now(UTC).astimezone(ZoneInfo(SEOUL))
    start = datetime.fromisoformat(today.json()["period_start"]).astimezone(ZoneInfo(SEOUL))
    assert (start.date(), start.hour) == (now_local.date(), 0)
    assert ranged.json()["period_start"].startswith("2026-09-30T15:00:00")
    assert ranged.json()["period_end"].startswith("2026-10-03T15:00:00")
    assert set(today.json()) >= {"calls", "completed_trips", "avg_wait_s", "distance_m"}


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        (
            {"period": "week", "date_from": "2026-10-01", "date_to": "2026-10-02"},
            "period",
            "period_conflict",
        ),
        ({"date_from": "2026-10-01"}, "date_to", "missing"),
        ({"date_from": "2026-10-03", "date_to": "2026-10-01"}, "date_to", "invalid_range"),
        ({"period": "year"}, "period", "enum"),
    ],
)
async def test_endpoint_rejects_bad_periods(
    api: tuple[httpx.AsyncClient, str], params: dict[str, str], field: str, code: str
) -> None:
    http, dj = api
    await _login(http, "region")

    response = await http.get(f"{API_V1_PREFIX}/stats/kpis", params={"region_id": dj, **params})

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert errors[0]["field"] == field and errors[0]["code"] == code


async def test_without_roads_the_direct_distance_is_a_straight_line(
    seeded_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SIM_ROADS", "false")
    get_settings.cache_clear()
    async with get_sessionmaker()() as session:
        region = await session.scalar(select(RegionRow).where(RegionRow.code == "DJ"))
        assert region is not None
        rows = await session.scalars(select(StopRow).where(StopRow.region_id == region.id))
        stops = {row.code: LatLng(row.lat, row.lng) for row in rows}
    straight = _direct_distance(region)(stops["DJ1"], stops["DJ2"])
    assert straight == distance_m(stops["DJ1"], stops["DJ2"])
    monkeypatch.setenv("SIM_ROADS", "true")
    get_settings.cache_clear()
    assert _direct_distance(region)(stops["DJ1"], stops["DJ2"]) > straight
