"""Shared test fixtures.

Every test that touches the database gets its own temporary SQLite file,
created with the real Alembic migrations (NFR-MNT-05), and its own upload folder.
Settings are pointed at them through environment variables, so tests never touch
backend/data/.

With TEST_DATABASE_URL set to a PostgreSQL server (any database on it the user may
connect to, e.g. postgresql+asyncpg://orrery:orrery@127.0.0.1:5432/postgres), each test
gets a new database on that server instead, dropped afterwards: the whole suite then
checks that every query also runs on PostgreSQL (NFR-PORT-01, D-181).
"""

import asyncio
import os
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from uuid import uuid4

# Test values for required settings, set before the app is imported, so the
# tests also run on a machine without a .env file.
os.environ.setdefault("SECRET_KEY", "test-secret-key-0000000000000000000000")
# The app's own simulator stays off in tests (fast, predictable); simulator tests start it.
os.environ.setdefault("SIM_ENABLED", "false")
# The seeded 06:00-22:00 week, whatever the developer's .env says (D-115); a real
# environment variable wins over .env, and test_sim_all_day.py switches it on itself.
os.environ.setdefault("SIM_ALL_DAY", "false")
# The tests' expectations were made at 150 calls a day; the app's default is 300 (D-192).
os.environ.setdefault("SIM_CALLS_PER_DAY", "150")
for _role in ("ADMIN", "REGION", "OPERATOR", "COUNSELOR"):
    os.environ.setdefault(f"DEMO_PASSWORD_{_role}", "test-password-123")

import httpx  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import make_url, pool, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import dispose_engine, get_engine, get_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from app.providers.factory import get_provider  # noqa: E402
from app.providers.mock.seed import region_folders, seed_region  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_SERVER_URL = os.environ.get("TEST_DATABASE_URL", "")


async def _on_server(statement: str) -> None:
    """Run one statement outside a transaction (CREATE and DROP DATABASE need that)."""
    engine = create_async_engine(
        make_url(TEST_SERVER_URL), isolation_level="AUTOCOMMIT", poolclass=pool.NullPool
    )
    async with engine.connect() as connection:
        await connection.execute(text(statement))
    await engine.dispose()


def _new_database(tmp_path: Path) -> tuple[str, Callable[[], None]]:
    """The URL of an empty database for one test, and how to remove it afterwards."""
    if not TEST_SERVER_URL:
        return f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}", lambda: None
    name = f"orrery_test_{uuid4().hex[:16]}"
    asyncio.run(_on_server(f'CREATE DATABASE "{name}"'))
    url = make_url(TEST_SERVER_URL).set(database=name)

    def drop() -> None:
        asyncio.run(_on_server(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))

    return url.render_as_string(hide_password=False), drop


def _clear_caches() -> None:
    get_settings.cache_clear()
    get_provider.cache_clear()
    # An engine left by a test that never disposed it would still point at that test's
    # database; the next test must get an engine for its own (D-181).
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()


@pytest.fixture
def database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A fresh, migrated, empty database for one test."""
    url, drop = _new_database(tmp_path)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["skip_logging"] = True
    command.upgrade(config, "head")

    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ORRERY_PROVIDER", "mock")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))  # uploads stay in the test folder
    # Due scheduled changes are applied by the tests themselves (apply_due_changes), not by
    # the app's background check, which only runs once at startup here.
    monkeypatch.setenv("CHANGE_CHECK_SECONDS", "3600")
    _clear_caches()
    yield url
    _clear_caches()
    drop()


@pytest.fixture
async def db(database_url: str) -> AsyncIterator[AsyncSession]:
    """A database session on the fresh test database (closed and reset afterwards)."""
    async with get_sessionmaker()() as session:
        yield session
    await dispose_engine()


@pytest.fixture
async def seeded_database(database_url: str) -> AsyncIterator[str]:
    """The fresh database with the demo seed loaded."""
    for folder in region_folders(get_settings().seed_dir):
        async with get_sessionmaker()() as session:
            await seed_region(session, folder, get_settings().sim_seed)
            await session.commit()
    yield database_url
    await dispose_engine()


@pytest.fixture
async def client(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    """An HTTP client talking to the app in-process (startup and shutdown included)."""
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    await dispose_engine()
