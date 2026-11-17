"""Audit log helper: who changed what, and when (requirements 7.1, NFR-PRIV-02).

Call write_audit() in the same database transaction as the change itself, before
the commit. If the change is rolled back, so is its audit entry, and the reverse.

    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="vehicle",
        entity_id=vehicle.id,
        actor_user_id=user.id,
        region_id=scope.target_region_id,
        before=old.model_dump(),
        after=new.model_dump(),
    )

What is stored:
- create: after = the new values; delete: before = the old values;
  update and status change: only the fields that changed, before and after.
- created_at / updated_at are left out (the entry has its own timestamp).
- Secrets and contact data are never stored: password, password_hash, token,
  csrf_token, phone and email become "[redacted]" (the entry still shows that
  the field changed). Pass redact={...} to hide more fields, e.g. a driver's name.
- pii_reveal entries record which fields were revealed, never their values:
  after={"fields": ["phone"]}.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from pydantic_core import to_jsonable_python
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id, utcnow
from app.schemas.enums import AuditAction
from app.store.models import AuditLogRow

REDACTED = "[redacted]"
ALWAYS_REDACTED = frozenset({"password", "password_hash", "token", "csrf_token", "phone", "email"})
IGNORED_FIELDS = frozenset({"created_at", "updated_at"})

Values = Mapping[str, Any]


def _clean(values: Values, redact: frozenset[str]) -> dict[str, Any]:
    """JSON-safe copy without timestamps, with sensitive values replaced."""
    result: dict[str, Any] = {}
    for key, value in values.items():
        if key in IGNORED_FIELDS:
            continue
        result[key] = REDACTED if key in redact else to_jsonable_python(value)
    return result


def audit_changes(
    before: Values | None, after: Values | None, *, redact: Iterable[str] = ()
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The before/after pair to store. With both given, only the changed fields."""
    hidden = ALWAYS_REDACTED | frozenset(redact)
    if before is None or after is None:
        return (
            _clean(before, hidden) if before is not None else None,
            _clean(after, hidden) if after is not None else None,
        )
    changed = [
        key
        for key in dict.fromkeys([*before, *after])  # keeps order, no duplicates
        if key not in IGNORED_FIELDS
        and to_jsonable_python(before.get(key)) != to_jsonable_python(after.get(key))
    ]
    return (
        _clean({key: before.get(key) for key in changed}, hidden),
        _clean({key: after.get(key) for key in changed}, hidden),
    )


async def write_audit(
    db: AsyncSession,
    *,
    action: AuditAction,
    entity: str,
    entity_id: str | None,
    actor_user_id: str | None,
    region_id: str | None = None,
    before: Values | None = None,
    after: Values | None = None,
    redact: Iterable[str] = (),
) -> AuditLogRow:
    """Add one audit entry to the current transaction. The caller commits."""
    stored_before, stored_after = audit_changes(before, after, redact=redact)
    row = AuditLogRow(
        id=new_id(),
        region_id=region_id,
        actor_user_id=actor_user_id,
        action=action.value,
        entity=entity,
        entity_id=entity_id,
        before=stored_before,
        after=stored_after,
        ts=utcnow(),
    )
    db.add(row)
    await db.flush()
    return row
