"""List speed check (NFR-PERF-01, PLAN 12.4): list endpoints answer in under 300 ms (p95)
with 50,000 rows in the table.

Run from backend/ (takes a few minutes; nothing outside a temporary folder is touched):

    python -m app.perf_lists                 # SQLite, as the console runs by default
    python -m app.perf_lists --database-url postgresql+asyncpg://user:pw@host/empty_db

1. A new database (a temporary SQLite file, or the empty database given) gets the
   migrations and the Daejeon demo seed.
2. The simulation backfills --days of history (340 by default: more than 50,000 calls
   and about 80,000 trips), then passengers and inquiries are topped up to 50,000 each.
3. The app answers in-process (no network) for the administrator; each request is sent
   --repeat times and its p95 is compared with the 300 ms budget.

Exit status 1 if any list misses the budget. Statistics (not lists) are timed for
information only.
"""

import argparse
import asyncio
import os
import random
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

BUDGET_MS = 300.0
TARGET_ROWS = 50_000
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


@dataclass(frozen=True)
class Case:
    name: str
    path: str
    params: dict[str, str]
    is_list: bool = True


def cases(vehicle_id: str, week_from: str, today: str) -> list[Case]:
    week = {"date_from": week_from, "date_to": today}
    return [
        Case("trips: newest first", "/api/v1/trips", {}),
        Case("trips: last 7 days", "/api/v1/trips", week),
        Case("trips: one vehicle", "/api/v1/trips", {"vehicle_id": vehicle_id}),
        Case("trips: longest first", "/api/v1/trips", {"sort": "distance_m:desc"}),
        Case("trips: search a stop", "/api/v1/trips", {"q": "science"}),
        Case("trips: page 200", "/api/v1/trips", {"page": "200", "page_size": "100"}),
        Case("calls: in progress", "/api/v1/calls", {"stage": "in_progress"}),
        Case("calls: reserved", "/api/v1/calls", {"stage": "reserved"}),
        Case("calls: completed", "/api/v1/calls", {"stage": "completed"}),
        Case("calls: search a phone", "/api/v1/calls", {"q": "1234"}),
        Case("calls: last 7 days", "/api/v1/calls", week),
        Case("passengers: newest first", "/api/v1/passengers", {}),
        Case("passengers: search", "/api/v1/passengers", {"q": "kim"}),
        Case("passengers: minors", "/api/v1/passengers", {"is_minor": "true"}),
        Case("passengers: page 500", "/api/v1/passengers", {"page": "500", "page_size": "100"}),
        Case("inquiries: newest first", "/api/v1/inquiries", {}),
        Case("inquiries: pending", "/api/v1/inquiries", {"status": "pending"}),
        Case("inquiries: search", "/api/v1/inquiries", {"q": "card"}),
        Case("vehicles", "/api/v1/vehicles", {}),
        Case("drivers", "/api/v1/drivers", {}),
        Case("stops", "/api/v1/stops", {}),
        Case("statistics: KPIs this month", "/api/v1/stats/kpis", {"period": "month"}, False),
        Case("statistics: charts this month", "/api/v1/stats/charts", {"period": "month"}, False),
    ]


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", help="an empty database to use instead of SQLite")
    parser.add_argument("--days", type=int, default=340, help="days of simulated history")
    parser.add_argument("--repeat", type=int, default=20, help="requests per case")
    parser.add_argument("--keep", action="store_true", help="keep the temporary folder")
    return parser.parse_args()


def _prepare_environment(work: Path, database_url: str | None) -> str:
    """Point the settings at the temporary database, upload folder and seed (Daejeon)."""
    seed = work / "seed"
    shutil.copytree(REPO_ROOT / "seed" / "daejeon-demo", seed / "daejeon-demo")
    url = database_url or f"sqlite+aiosqlite:///{(work / 'perf.db').as_posix()}"
    os.environ.update(
        {
            "DATABASE_URL": url,
            "SEED_DIR": str(seed),
            "UPLOAD_DIR": str(work / "uploads"),
            "SIM_ENABLED": "false",
            "ORRERY_PROVIDER": "mock",
            "LOG_LEVEL": "WARNING",
        }
    )
    return url


async def _build(url: str, days: int) -> dict[str, int]:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import func, insert, select

    from app.core.config import get_settings
    from app.core.db import dispose_engine, get_sessionmaker, new_id
    from app.providers.mock.models import CallRow, InquiryRow, PassengerRow, RegionRow, TripRow
    from app.providers.mock.runtime import SimulationRuntime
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
        await session.commit()

    started = time.perf_counter()
    runtime = SimulationRuntime(
        sessionmaker, seed=settings.sim_seed, speed=1, start=datetime.now(UTC), backfill_days=days
    )
    await runtime.load()
    await runtime.backfill()
    print(f"  {days} days of history simulated in {time.perf_counter() - started:.0f} s")

    async with sessionmaker() as session:
        region_id = await session.scalar(select(RegionRow.id).where(RegionRow.code == "DJ"))
        assert region_id is not None
        rng = random.Random(12)
        now = datetime.now(UTC)

        passengers = int(await session.scalar(select(func.count()).select_from(PassengerRow)) or 0)
        rows: list[dict[str, Any]] = []
        for number in range(passengers + 1, TARGET_ROWS + 1):
            rows.append(
                {
                    "id": new_id(),
                    "region_id": region_id,
                    "public_id": f"DJ{number:06d}",
                    "nickname": f"rider{number}",
                    "signup_type": rng.choice(("app_phone", "app_email", "app_social")),
                    "is_minor": rng.random() < 0.05,
                    "phone": f"010-0000-{number % 10_000:04d}",
                    "email": None,
                    "signed_up_at": now - timedelta(seconds=rng.randrange(400 * 86_400)),
                    "status": "active",
                }
            )
        for start in range(0, len(rows), 5_000):
            await session.execute(insert(PassengerRow), rows[start : start + 5_000])

        riders = (await session.scalars(select(PassengerRow.id).limit(1_000))).all()
        inquiries = int(await session.scalar(select(func.count()).select_from(InquiryRow)) or 0)
        rows = []
        for number in range(inquiries, TARGET_ROWS):
            answered = rng.random() < 0.7
            created = now - timedelta(seconds=rng.randrange(days * 86_400))
            rows.append(
                {
                    "id": new_id(),
                    "region_id": region_id,
                    "passenger_id": rng.choice(riders),
                    "type": rng.choice(("payment", "usage", "lost_item", "driver", "other")),
                    "title": f"Question {number} about my card payment",
                    "body": "A generated inquiry for the list speed check.",
                    "status": "answered" if answered else "pending",
                    "answer": "Thank you, this is fixed." if answered else None,
                    "answered_at": created + timedelta(hours=2) if answered else None,
                    "created_at": created,
                    "updated_at": created,
                }
            )
        for start in range(0, len(rows), 5_000):
            await session.execute(insert(InquiryRow), rows[start : start + 5_000])
        await session.commit()

        counts = {
            model.__tablename__: int(
                await session.scalar(select(func.count()).select_from(model)) or 0
            )
            for model in (TripRow, CallRow, PassengerRow, InquiryRow)
        }
    await dispose_engine()
    return counts


async def _measure(repeat: int) -> list[tuple[Case, list[float]]]:
    import httpx
    from sqlalchemy import select

    from app.api.deps import CSRF_HEADER
    from app.core.config import get_settings
    from app.core.db import get_sessionmaker
    from app.main import create_app
    from app.providers.mock.models import RegionRow, VehicleRow

    async with get_sessionmaker()() as session:
        region = (await session.scalars(select(RegionRow).where(RegionRow.code == "DJ"))).one()
        vehicle_id = await session.scalar(
            select(VehicleRow.id).where(VehicleRow.display_name == "DJ01")
        )
    assert vehicle_id is not None
    today = datetime.now(UTC).date()
    plan = cases(vehicle_id, (today - timedelta(days=6)).isoformat(), today.isoformat())

    app = create_app()
    results: list[tuple[Case, list[float]]] = []
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://perf") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={
                    "username": "demo.admin",
                    "password": get_settings().demo_password_admin.get_secret_value(),
                },
            )
            login.raise_for_status()
            client.headers[CSRF_HEADER] = login.json()["csrf_token"]
            for case in plan:
                params = {"region_id": region.id, **case.params}
                await client.get(case.path, params=params)  # warm-up, not counted
                timings = []
                for _ in range(repeat):
                    started = time.perf_counter()
                    response = await client.get(case.path, params=params)
                    timings.append((time.perf_counter() - started) * 1000)
                    if response.status_code != 200:
                        raise SystemExit(f"{case.name}: HTTP {response.status_code}")
                results.append((case, timings))
    return results


def _p95(timings: list[float]) -> float:
    return statistics.quantiles(timings, n=20, method="inclusive")[-1]


def main() -> None:
    args = _arguments()
    work = Path(tempfile.mkdtemp(prefix="orrery-perf-"))
    try:
        url = _prepare_environment(work, args.database_url)
        print(f"Database: {url.split('@')[-1]}")
        print("Building the data ...")
        counts = asyncio.run(_build(url, args.days))
        for table, count in counts.items():
            print(f"  {table:<12}{count:>9,}")
        print(f"Timing {args.repeat} requests per case (budget p95 < {BUDGET_MS:.0f} ms):")
        results = asyncio.run(_measure(args.repeat))
    finally:
        if args.keep:
            print(f"Kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)

    print(f"  {'case':<32}{'median':>9}{'p95':>9}{'max':>9}")
    failures = []
    for case, timings in results:
        p95 = _p95(timings)
        mark = "" if not case.is_list else ("  ok" if p95 < BUDGET_MS else "  TOO SLOW")
        if case.is_list and p95 >= BUDGET_MS:
            failures.append(case.name)
        print(
            f"  {case.name:<32}{statistics.median(timings):>7.0f}ms{p95:>7.0f}ms"
            f"{max(timings):>7.0f}ms{mark}"
        )
    if failures:
        print(f"{len(failures)} list(s) over budget: " + ", ".join(failures))
        sys.exit(1)
    print("Every list is within budget.")


if __name__ == "__main__":
    main()
