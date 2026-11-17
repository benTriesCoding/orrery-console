"""App versions in the console store (FR-APP-04): list, read, the current version of each
app and platform, and registering a new one.

Versions are console data like app content (Q-3 default, D-145) and are never edited or
deleted (D-156). The API (app/api/v1/app_versions.py) checks permissions, the region and
the body; these functions never commit.
"""

from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id, utcnow
from app.providers.errors import NotFoundError
from app.schemas.content import AppVersion
from app.schemas.enums import AppKind, AppPlatform, SortDirection
from app.schemas.query import Query
from app.store.models import AppVersionRow
from app.store.users import display_names

VERSION_SORT_FIELDS = ("released_at", "version_code")
VERSION_SEARCH_FIELDS = ("version_name",)
AUDIT_ENTITY = "app_version"
AUDIT_REDACT = ("release_notes",)
PAIRS = [(app, platform) for app in AppKind for platform in AppPlatform]
"""Every app and platform, in the order the page shows them."""


def _statement(region_id: str, query: Query) -> Select[Any]:
    statement = select(AppVersionRow).where(AppVersionRow.region_id == region_id)
    for name in ("app", "platform"):
        value = query.filters.get(name)
        if isinstance(value, str):
            statement = statement.where(getattr(AppVersionRow, name) == value)
    if query.q:
        text = query.q.casefold()
        statement = statement.where(
            or_(func.lower(AppVersionRow.version_name).contains(text, autoescape=True))
        )
    order: list[Any] = []
    for spec in query.sort:
        column = getattr(AppVersionRow, spec.field)
        order.append(column.desc() if spec.direction == SortDirection.DESC else column.asc())
    # Newest first; the higher code first for two registered at the same moment.
    return statement.order_by(
        *order,
        AppVersionRow.released_at.desc(),
        AppVersionRow.version_code.desc(),
        AppVersionRow.id,
    )


async def list_versions(
    db: AsyncSession, region_id: str, query: Query
) -> tuple[list[AppVersionRow], int]:
    """One page and the total. Filters: app, platform; q searches the version name."""
    statement = _statement(region_id, query)
    total = await db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = (await db.scalars(statement.offset(query.offset).limit(query.page_size))).all()
    return list(rows), int(total or 0)


async def get_version(db: AsyncSession, region_id: str, version_id: str) -> AppVersionRow:
    row = await db.get(AppVersionRow, version_id)
    if row is None or row.region_id != region_id:
        raise NotFoundError("app version", version_id)
    return row


async def latest(
    db: AsyncSession, region_id: str, app: AppKind, platform: AppPlatform
) -> AppVersionRow | None:
    """The version with the highest code of an app on a platform, if any."""
    return await db.scalar(
        select(AppVersionRow)
        .where(
            AppVersionRow.region_id == region_id,
            AppVersionRow.app == app.value,
            AppVersionRow.platform == platform.value,
        )
        .order_by(AppVersionRow.version_code.desc())
        .limit(1)
    )


async def current_versions(db: AsyncSession, region_id: str) -> list[AppVersionRow]:
    """The latest version of every app and platform that has one, rider apps first."""
    found = [await latest(db, region_id, app, platform) for app, platform in PAIRS]
    return [row for row in found if row is not None]


async def create_version(
    db: AsyncSession,
    region_id: str,
    values: dict[str, Any],
    user_id: str | None,
    *,
    external_ref: str | None = None,
) -> AppVersionRow:
    row = AppVersionRow(
        id=new_id(),
        region_id=region_id,
        created_by=user_id,
        external_ref=external_ref,
        **{"released_at": utcnow(), **values},
    )
    db.add(row)
    await db.flush()
    return row


def audit_values(row: AppVersionRow) -> dict[str, Any]:
    return {
        name: getattr(row, name)
        for name in (
            "app",
            "platform",
            "version_name",
            "version_code",
            "min_required_code",
            "download_url",
            "release_notes",
        )
    }


async def to_versions(db: AsyncSession, rows: list[AppVersionRow]) -> list[AppVersion]:
    names = await display_names(db, [row.created_by for row in rows])
    return [
        AppVersion.model_validate(row).model_copy(
            update={"created_by_name": names.get(row.created_by or "")}
        )
        for row in rows
    ]
