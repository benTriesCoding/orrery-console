"""Per-user permission settings in the console store (FR-USER-03): permission_grants rows.

A user row replaces the role's actions on one module for one account (see
app/core/permissions.py). The API (app/api/v1/account_permissions.py) checks who may
change them and what is allowed; these functions only read and write the rows. They never
commit; the caller commits once per request.
"""

from collections.abc import Iterable, Mapping

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id
from app.core.permissions import Action, Module
from app.schemas.enums import Role
from app.store.models import PermissionGrantRow

Overrides = dict[str, list[str]]


async def role_grants(db: AsyncSession, role: Role) -> list[PermissionGrantRow]:
    rows = await db.scalars(select(PermissionGrantRow).where(PermissionGrantRow.role == role))
    return list(rows.all())


async def user_grants(db: AsyncSession, user_id: str) -> list[PermissionGrantRow]:
    rows = await db.scalars(select(PermissionGrantRow).where(PermissionGrantRow.user_id == user_id))
    return list(rows.all())


async def users_with_grants(db: AsyncSession, user_ids: Iterable[str]) -> set[str]:
    """Which of these accounts have their own setting for at least one module."""
    ids = list(user_ids)
    if not ids:
        return set()
    found = await db.scalars(
        select(PermissionGrantRow.user_id).where(PermissionGrantRow.user_id.in_(ids)).distinct()
    )
    return {user_id for user_id in found.all() if user_id is not None}


def overrides_of(rows: Iterable[PermissionGrantRow]) -> Overrides:
    """The rows as {module: [actions]}, sorted by module, for the audit log."""
    return {row.module: list(row.actions) for row in sorted(rows, key=lambda r: r.module)}


async def replace_user_grants(
    db: AsyncSession, user_id: str, overrides: Mapping[Module, Iterable[Action]]
) -> None:
    """The account's settings become exactly these modules (no row = the role's defaults)."""
    await clear_user_grants(db, user_id)
    for module, actions in overrides.items():
        db.add(
            PermissionGrantRow(
                id=new_id(),
                user_id=user_id,
                module=module.value,
                actions=[action.value for action in Action if action in set(actions)],
            )
        )
    await db.flush()


async def clear_user_grants(db: AsyncSession, user_id: str) -> Overrides:
    """Remove the account's settings; returns what they were."""
    removed = overrides_of(await user_grants(db, user_id))
    if removed:
        await db.execute(delete(PermissionGrantRow).where(PermissionGrantRow.user_id == user_id))
    return removed
