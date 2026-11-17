"""Database layer: one async engine, sessions, and the shared declarative Base.

- Async SQLAlchemy 2 with aiosqlite (D-004); the same code runs on PostgreSQL
  with asyncpg by changing DATABASE_URL (NFR-PORT-01).
- One Base (one MetaData) for every table, console store and mock provider
  alike, so Alembic sees them all.
- Datetimes are stored as UTC and always come back timezone-aware.
- Tables are created and changed only by Alembic migrations (NFR-MNT-05).
"""

import importlib
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar

from sqlalchemy import DateTime, MetaData, String, event, text
from sqlalchemy.engine import Dialect, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings
from app.schemas.health import ComponentHealth, HealthStatus

# Modules that define tables. Alembic and the tests import them through import_all_models().
MODEL_MODULES = ("app.store.models", "app.providers.mock.models")

# Predictable constraint names, so migrations work the same on SQLite and PostgreSQL.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Stores datetimes in UTC and returns them timezone-aware (SQLite drops the zone)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware UTC datetimes")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {datetime: UTCDateTime()}


class RecordMixin:
    """id, created_at, updated_at and external_ref (requirements 5.1)."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    external_ref: Mapped[str | None] = mapped_column(String(100))


def import_all_models() -> None:
    """Import every module that defines tables, so Base.metadata knows all of them."""
    for module in MODEL_MODULES:
        importlib.import_module(module)


# ---------------------------------------------------------------- engine and sessions


def _ensure_sqlite_folder(url: str) -> None:
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)


def _sqlite_on_connect(dbapi_connection: Any, connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")  # SQLite ignores foreign keys unless asked
    cursor.execute("PRAGMA journal_mode=WAL")  # readers do not block the writer
    cursor.execute("PRAGMA busy_timeout=5000")  # wait up to 5 s for a lock
    cursor.close()


def create_engine_for(url: str) -> AsyncEngine:
    """Build an engine for a URL. Tests use this with their own temporary database."""
    _ensure_sqlite_folder(url)
    engine = create_async_engine(url, hide_parameters=True)  # no stored values in error logs
    if engine.dialect.name == "sqlite":
        event.listen(engine.sync_engine, "connect", _sqlite_on_connect)
    return engine


@lru_cache
def get_engine() -> AsyncEngine:
    return create_engine_for(get_settings().database_url)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, closed afterwards."""
    async with get_sessionmaker()() as session:
        yield session


async def dispose_engine() -> None:
    """Close all pooled connections (called at shutdown)."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()


async def check_database() -> ComponentHealth:
    """Run SELECT 1 and report how long it took (NFR-OBS-02)."""
    started = time.perf_counter()
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:
        return ComponentHealth(status=HealthStatus.ERROR, detail=type(exc).__name__)
    latency = round((time.perf_counter() - started) * 1000, 2)
    return ComponentHealth(status=HealthStatus.OK, latency_ms=latency)
