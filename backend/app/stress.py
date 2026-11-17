"""Stress check (PLAN 13.6, D-196): a busy Daejeon - 2,000 calls a day, 30 vehicles and
2,000 riders by default - with the simulation running at 60x through the morning peak while
the dashboard's and the lists' requests are timed.

Run from backend/ (takes a few minutes; nothing outside a temporary folder is touched):

    python -m app.stress
    python -m app.stress --calls-per-day 3000 --vehicles 40 --database-url postgresql+asyncpg://...

1. A new database (a temporary SQLite file, or the empty database given) gets the
   migrations and a copy of the Daejeon demo seed with --vehicles vehicles (copies of DJ01
   with their own drivers and schedules) and --riders riders.
2. The simulation starts at 07:00 on the latest Tuesday to Friday and backfills --days of history at
   --calls-per-day (personas, D-195), then runs live at 60x: one simulated minute per
   second, through the morning peak.
3. Meanwhile (--minutes, 3 by default: three simulated hours from 07:00) the app answers
   in-process for the administrator: the dashboard's snapshot and planned routes, and the
   lists, each request --repeat times spread over the run. Every simulation tick (one a
   second, as in the app) is timed too.
4. The day before the start is checked for plausible KPIs.

Budgets (exit status 1 if one is missed): lists p95 < 300 ms (NFR-PERF-01), the snapshot
and the routes p95 < 1,000 ms, a tick p95 < 1,000 ms (a tick must end before the next one
starts), and the KPI ranges below.
"""

import argparse
import asyncio
import contextlib
import json
import os
import random
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

LIST_BUDGET_MS = 300.0
LIVE_BUDGET_MS = 1_000.0
TICK_BUDGET_MS = 1_000.0
SPEED = 60.0
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SEOUL = ZoneInfo("Asia/Seoul")  # the Daejeon demo region's time zone


@dataclass(frozen=True)
class Case:
    name: str
    path: str
    params: dict[str, Any]
    budget_ms: float | None  # None: timed for information only


@dataclass
class Plausible:
    """A KPI and the range a busy but working service should stay in."""

    name: str
    value: float | None
    low: float
    high: float
    unit: str = ""

    @property
    def ok(self) -> bool:
        return self.value is not None and self.low <= self.value <= self.high


@dataclass
class Report:
    history_s: float = 0.0
    counts: dict[str, int] = field(default_factory=dict)
    ticks_ms: list[float] = field(default_factory=list)
    timings: list[tuple[Case, list[float]]] = field(default_factory=list)
    kpis: list[Plausible] = field(default_factory=list)


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--database-url", help="an empty database to use instead of SQLite")
    parser.add_argument("--calls-per-day", type=float, default=2000.0, help="weekday calls")
    parser.add_argument("--vehicles", type=int, default=30, help="vehicles in service")
    parser.add_argument("--riders", type=int, default=2000, help="registered riders")
    parser.add_argument("--days", type=int, default=7, help="days of history before the start")
    parser.add_argument("--minutes", type=float, default=3.0, help="wall minutes of live running")
    parser.add_argument("--repeat", type=int, default=10, help="requests per case")
    parser.add_argument("--keep", action="store_true", help="keep the temporary folder")
    return parser.parse_args(argv)


def peak_start(now: datetime) -> datetime:
    """07:00 Seoul time on the latest Tuesday to Friday before `now` (UTC), so the day
    before, whose KPIs are checked, is a weekday too (the copied vehicles rest at weekends)."""
    day = now.astimezone(SEOUL).date() - timedelta(days=1)
    while not 1 <= day.weekday() <= 4:
        day -= timedelta(days=1)
    return datetime(day.year, day.month, day.day, 7, tzinfo=SEOUL).astimezone(UTC)


def busy_seed(target: Path, vehicles: int) -> None:
    """Copy the Daejeon seed and give it `vehicles` vehicles (DJ01's copies) with drivers."""
    folder = target / "daejeon-demo"
    shutil.copytree(REPO_ROOT / "seed" / "daejeon-demo", folder)
    fleet = json.loads((folder / "vehicles.json").read_text("utf-8"))
    drivers = json.loads((folder / "drivers.json").read_text("utf-8"))
    model_vehicle = fleet[0]
    model_driver = drivers[0]
    in_service = sum(1 for vehicle in fleet if not vehicle.get("test_vehicle"))
    for number in range(in_service + 1, vehicles + 1):
        name = f"DJ{number:02d}"
        fleet.append(
            {**model_vehicle, "display_name": name, "plate_number": f"00바{2000 + number}"}
        )
        drivers.append(
            {
                **model_driver,
                "key": f"stress-driver-{number}",
                "name": f"시험기사{number:02d}",
                "phone": f"010-0000-{9000 + number:04d}",
                "default_vehicle": name,
            }
        )
    (folder / "vehicles.json").write_text(json.dumps(fleet, ensure_ascii=False), "utf-8")
    (folder / "drivers.json").write_text(json.dumps(drivers, ensure_ascii=False), "utf-8")


def _prepare_environment(work: Path, args: argparse.Namespace) -> str:
    seed = work / "seed"
    busy_seed(seed, args.vehicles)
    url = args.database_url or f"sqlite+aiosqlite:///{(work / 'stress.db').as_posix()}"
    os.environ.update(
        {
            "DATABASE_URL": url,
            "SEED_DIR": str(seed),
            "UPLOAD_DIR": str(work / "uploads"),
            "SIM_ENABLED": "false",  # the check runs its own simulation
            "SIM_ALL_DAY": "false",
            "SIM_CALLS_PER_DAY": str(args.calls_per_day),
            "ORRERY_PROVIDER": "mock",
            "LOG_LEVEL": "WARNING",
        }
    )
    return url


async def _prepare_database(url: str, riders: int) -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import func, insert, select

    from app.core.config import get_settings
    from app.core.db import dispose_engine, get_sessionmaker, new_id
    from app.providers.mock.models import PassengerRow, RegionRow
    from app.providers.mock.seed import region_folders, seed_region
    from app.seed import seed_accounts

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["skip_logging"] = True
    await asyncio.to_thread(command.upgrade, config, "head")
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    for folder in region_folders(settings.seed_dir):
        async with sessionmaker() as session:
            await seed_region(session, folder, settings.sim_seed)
            await session.commit()
    async with sessionmaker() as session:
        await seed_accounts(session, settings)
        region_id = await session.scalar(select(RegionRow.id).where(RegionRow.code == "DJ"))
        have = int(await session.scalar(select(func.count()).select_from(PassengerRow)) or 0)
        rng = random.Random(7)
        signed_up = datetime(2026, 1, 1, tzinfo=UTC)
        rows = [
            {
                "id": new_id(),
                "region_id": region_id,
                "public_id": f"DJ{number:06d}",
                "nickname": f"rider{number}",
                "signup_type": rng.choice(("app_phone", "app_email", "app_social")),
                "is_minor": rng.random() < 0.05,
                "phone": f"010-0001-{number % 10_000:04d}",
                "email": None,
                "signed_up_at": signed_up + timedelta(hours=number),
                "status": "active",
            }
            for number in range(have + 1, riders + 1)
        ]
        if rows:
            await session.execute(insert(PassengerRow), rows)
        await session.commit()
    await dispose_engine()


def cases(region_id: str, vehicle_ids: list[str], day: date) -> list[Case]:
    one_day = {"date_from": day.isoformat(), "date_to": day.isoformat()}
    week = {"date_from": (day - timedelta(days=6)).isoformat(), "date_to": day.isoformat()}
    region = {"region_id": region_id}
    return [
        Case("dashboard: snapshot", "/api/v1/live/snapshot", region, LIVE_BUDGET_MS),
        Case(
            "dashboard: planned routes",
            "/api/v1/live/routes",
            {**region, "vehicle_id": vehicle_ids},
            LIVE_BUDGET_MS,
        ),
        Case(
            "calls: in progress",
            "/api/v1/calls",
            {**region, "stage": "in_progress"},
            LIST_BUDGET_MS,
        ),
        Case("calls: today", "/api/v1/calls", {**region, **one_day}, LIST_BUDGET_MS),
        Case("calls: last 7 days", "/api/v1/calls", {**region, **week}, LIST_BUDGET_MS),
        Case("trips: today", "/api/v1/trips", {**region, **one_day}, LIST_BUDGET_MS),
        Case(
            "trips: one vehicle",
            "/api/v1/trips",
            {**region, "vehicle_id": vehicle_ids[0]},
            LIST_BUDGET_MS,
        ),
        Case("vehicles", "/api/v1/vehicles", region, LIST_BUDGET_MS),
        Case("statistics: KPIs today", "/api/v1/stats/kpis", {**region, **one_day}, None),
    ]


async def _run(args: argparse.Namespace, report: Report) -> None:
    import httpx
    from sqlalchemy import func, select

    from app.api.deps import CSRF_HEADER
    from app.core.config import get_settings
    from app.core.db import dispose_engine, get_sessionmaker
    from app.main import create_app
    from app.providers.factory import get_provider
    from app.providers.mock.kpis import compute_kpis
    from app.providers.mock.models import CallRow, EventRow, RegionRow, TripRow, VehicleRow
    from app.providers.mock.runtime import SimulationRuntime
    from app.schemas.query import RegionScope
    from simulator.clock import SimClock

    settings = get_settings()
    sessionmaker = get_sessionmaker()
    start = peak_start(datetime.now(UTC))
    runtime = SimulationRuntime(
        sessionmaker,
        seed=settings.sim_seed,
        speed=SPEED,
        start=start,
        backfill_days=args.days,
        calls_per_day=args.calls_per_day,
    )
    began = time.perf_counter()
    await runtime.load()
    await runtime.backfill()
    report.history_s = time.perf_counter() - began
    # Simulated time starts at the start now, not when the backfill began: the live run
    # goes through the morning peak. Ticks every second, as the app does, each one timed.
    runtime.clock = SimClock(start, speed=SPEED)

    async def ticking() -> None:
        while True:
            await asyncio.sleep(1.0)
            began = time.perf_counter()
            await runtime.tick()
            report.ticks_ms.append((time.perf_counter() - began) * 1000)

    ticker = asyncio.create_task(ticking())

    async with sessionmaker() as session:
        region = (await session.scalars(select(RegionRow).where(RegionRow.code == "DJ"))).one()
        vehicle_ids = list(
            (
                await session.scalars(
                    select(VehicleRow.id)
                    .where(VehicleRow.region_id == region.id)
                    .order_by(VehicleRow.display_name)
                )
            ).all()
        )
        for model in (CallRow, TripRow, EventRow):
            report.counts[model.__tablename__] = int(
                await session.scalar(select(func.count()).select_from(model)) or 0
            )
        report.counts["vehicles"] = len(vehicle_ids)
        report.kpis = await _plausible(session, region, start, compute_kpis, RegionScope)

    app = create_app()
    try:
        async with app.router.lifespan_context(app):
            get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://stress") as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "username": "demo.admin",
                        "password": settings.demo_password_admin.get_secret_value(),
                    },
                )
                login.raise_for_status()
                client.headers[CSRF_HEADER] = login.json()["csrf_token"]
                deadline = time.monotonic() + args.minutes * 60
                day = start.astimezone(SEOUL).date()
                plan = cases(region.id, vehicle_ids, day)
                timings: dict[str, list[float]] = {case.name: [] for case in plan}
                rounds = 0
                # Spread the requests over the live run, so they meet ticks of every size.
                while time.monotonic() < deadline or rounds < args.repeat:
                    for case in plan:
                        timings[case.name].append(await _timed(client, case))
                    rounds += 1
                    await asyncio.sleep(max(0.0, args.minutes * 60 / args.repeat - 1))
                report.timings = [(case, timings[case.name]) for case in plan]
    finally:
        ticker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await ticker
        await dispose_engine()


async def _timed(client: Any, case: Case) -> float:
    began = time.perf_counter()
    response = await client.get(case.path, params=case.params)
    took = (time.perf_counter() - began) * 1000
    if response.status_code != 200:
        raise SystemExit(f"HTTP {response.status_code}: {response.text[:200]}")
    return took


async def _plausible(
    session: Any, region: Any, start: datetime, compute_kpis: Any, scope_type: Any
) -> list[Plausible]:
    """The KPIs of the full day before the start, against plausible ranges."""
    local = start.astimezone(SEOUL)
    day_end = datetime(local.year, local.month, local.day, tzinfo=SEOUL).astimezone(UTC)
    day_start = day_end - timedelta(days=1)
    scope = scope_type(region_ids=frozenset({region.id}))
    kpis = await compute_kpis(session, region, scope, day_start, day_end, now=day_end)
    completed = kpis.completed_trips / kpis.calls if kpis.calls else None
    wait_min = kpis.avg_wait_s / 60 if kpis.avg_wait_s is not None else None
    return [
        Plausible("calls that day", float(kpis.calls), 500, 5000),
        Plausible("completed", completed, 0.6, 0.9, "share"),
        Plausible("average wait", wait_min, 2, 20, "min"),
        Plausible("detour (distance)", kpis.detour_rate_distance_pct, 0, 60, "%"),
        Plausible("riders per vehicle-hour", kpis.occupancy, 0.5, 15),
        Plausible("pooled rides", kpis.pooling_ratio, 0.1, 0.9, "share"),
    ]


def p95(timings: list[float]) -> float:
    if len(timings) < 2:
        return timings[0] if timings else 0.0
    return statistics.quantiles(timings, n=20, method="inclusive")[-1]


def print_report(report: Report, args: argparse.Namespace) -> list[str]:
    """Print the results; returns what missed its budget or range."""
    failures: list[str] = []
    days = args.days
    print(f"History: {days} days in {report.history_s:.0f} s")
    for name, count in report.counts.items():
        print(f"  {name:<12}{count:>9,}")
    print("KPIs of the last full day (plausible range):")
    for kpi in report.kpis:
        shown = "n/a" if kpi.value is None else f"{kpi.value:.2f}"
        mark = "ok" if kpi.ok else "OUT OF RANGE"
        print(f"  {kpi.name:<26}{shown:>9} {kpi.unit:<6}({kpi.low:g}-{kpi.high:g})  {mark}")
        if not kpi.ok:
            failures.append(kpi.name)
    ticks = report.ticks_ms
    if ticks:
        tick_p95 = p95(ticks)
        mark = "ok" if tick_p95 < TICK_BUDGET_MS else "TOO SLOW"
        print(
            f"Live at {SPEED:g}x: {len(ticks)} ticks, median {statistics.median(ticks):.0f} ms, "
            f"p95 {tick_p95:.0f} ms, max {max(ticks):.0f} ms (budget {TICK_BUDGET_MS:.0f})  {mark}"
        )
        if tick_p95 >= TICK_BUDGET_MS:
            failures.append("ticks")
    print(f"  {'request':<30}{'median':>9}{'p95':>9}{'max':>9}  budget")
    for case, timings in report.timings:
        value = p95(timings)
        if case.budget_ms is None:
            verdict = "(information)"
        elif value < case.budget_ms:
            verdict = f"{case.budget_ms:.0f} ms ok"
        else:
            verdict = f"{case.budget_ms:.0f} ms TOO SLOW"
            failures.append(case.name)
        print(
            f"  {case.name:<30}{statistics.median(timings):>7.0f}ms{value:>7.0f}ms"
            f"{max(timings):>7.0f}ms  {verdict}"
        )
    return failures


def main(argv: list[str] | None = None) -> None:
    args = _arguments(argv)
    work = Path(tempfile.mkdtemp(prefix="orrery-stress-"))
    report = Report()
    try:
        url = _prepare_environment(work, args)
        print(f"Database: {url.split('@')[-1]}")
        print(
            f"Daejeon with {args.vehicles} vehicles, {args.riders:,} riders and "
            f"{args.calls_per_day:,.0f} calls a weekday; {args.days} days of history ..."
        )
        asyncio.run(_prepare_database(url, args.riders))
        asyncio.run(_run(args, report))
    finally:
        if args.keep:
            print(f"Kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    failures = print_report(report, args)
    if failures:
        print(f"{len(failures)} check(s) failed: " + ", ".join(failures))
        sys.exit(1)
    print("Every check is within budget.")


if __name__ == "__main__":
    main()
