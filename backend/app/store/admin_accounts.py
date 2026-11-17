"""Admin accounts in the console store (FR-USER-01/02): list, read, create, edit.

The API (app/api/v1/accounts.py) checks permissions, roles, regions and operators; these
functions only read and write admin_users. They never commit; the caller commits once per
request.

The list is filtered and sorted in Python after one query: a console has a few dozen
accounts, and "may work in region X" (an admin may work everywhere; region_ids is a JSON
list) is the same on every database that way.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id, utcnow
from app.core.security import hash_password
from app.providers.errors import NotFoundError
from app.schemas.enums import Role, SortDirection
from app.schemas.query import Query, SortSpec
from app.store.models import AdminUserRow

ACCOUNT_SORT_FIELDS = ("username", "display_name", "role", "created_at", "last_login_at")
ACCOUNT_SEARCH_FIELDS = ("username", "display_name")
DEFAULT_SORT = SortSpec(field="created_at", direction=SortDirection.DESC)


def _sort_key(field: str, descending: bool) -> Callable[[AdminUserRow], tuple[bool, Any]]:
    """Sort by one column, text ignoring case; empty values (never logged in) come last."""

    def key(row: AdminUserRow) -> tuple[bool, Any]:
        value = getattr(row, field)
        if isinstance(value, str):
            value = value.casefold()
        present = value is not None
        # Sorted in reverse when descending, so empty values need the smaller flag then.
        return (present if descending else not present, value)

    return key


def may_work_in(row: AdminUserRow, region_id: str) -> bool:
    return row.role == Role.ADMIN or region_id in (row.region_ids or [])


async def list_accounts(db: AsyncSession, query: Query) -> tuple[list[AdminUserRow], int]:
    """One page of accounts and the total. Default order: newest registration first.

    Filters: role, is_active, region (accounts that may work in that region).
    q searches username and display name (case-insensitive, part of the text).
    """
    statement = select(AdminUserRow)
    if (role := query.filters.get("role")) is not None:
        statement = statement.where(AdminUserRow.role == role)
    if (is_active := query.filters.get("is_active")) is not None:
        statement = statement.where(AdminUserRow.is_active.is_(bool(is_active)))
    if query.q:
        fields = [query.q_field] if query.q_field else list(ACCOUNT_SEARCH_FIELDS)
        text = query.q.casefold()
        statement = statement.where(
            or_(
                *(
                    func.lower(getattr(AdminUserRow, field)).contains(text, autoescape=True)
                    for field in fields
                )
            )
        )
    rows = list((await db.scalars(statement)).all())
    if isinstance(region := query.filters.get("region"), str):
        rows = [row for row in rows if may_work_in(row, region)]

    # Stable sorts, least important first: username breaks every tie.
    rows.sort(key=_sort_key("username", descending=False))
    for spec in reversed(query.sort or [DEFAULT_SORT]):
        descending = spec.direction == SortDirection.DESC
        rows.sort(key=_sort_key(spec.field, descending), reverse=descending)
    return rows[query.offset : query.offset + query.page_size], len(rows)


async def get_account(db: AsyncSession, account_id: str) -> AdminUserRow:
    row = await db.get(AdminUserRow, account_id)
    if row is None:
        raise NotFoundError("account", account_id)
    return row


async def username_taken(db: AsyncSession, username: str) -> bool:
    """True if any account (active or not) has this username, ignoring case."""
    found = await db.scalar(
        select(AdminUserRow.id).where(func.lower(AdminUserRow.username) == username.casefold())
    )
    return found is not None


async def count_active_admins(db: AsyncSession) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(AdminUserRow)
        .where(AdminUserRow.role == Role.ADMIN, AdminUserRow.is_active.is_(True))
    )
    return int(count or 0)


async def create_account(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    display_name: str,
    role: Role,
    operator_id: str | None,
    region_ids: list[str],
    locale: str,
) -> AdminUserRow:
    """A new active account that must change its password at first login."""
    row = AdminUserRow(
        id=new_id(),
        username=username,
        display_name=display_name,
        role=role.value,
        affiliation_operator_id=operator_id,
        region_ids=region_ids,
        # Opens in its first region; admins open in the first region the console lists.
        default_region_id=region_ids[0] if region_ids else None,
        locale=locale,
        is_active=True,
        password_hash=hash_password(password),
        must_change_password=True,
    )
    db.add(row)
    await db.flush()
    return row


def account_values(row: AdminUserRow) -> dict[str, Any]:
    """The fields the audit log compares (never the password hash or lockout counters)."""
    return {
        "username": row.username,
        "display_name": row.display_name,
        "role": row.role,
        "affiliation_operator_id": row.affiliation_operator_id,
        "region_ids": list(row.region_ids or []),
        "default_region_id": row.default_region_id,
        "locale": row.locale,
        "is_active": row.is_active,
        "must_change_password": row.must_change_password,
    }


def is_locked(row: AdminUserRow, now: datetime | None = None) -> bool:
    return row.locked_until is not None and row.locked_until > (now or utcnow())
