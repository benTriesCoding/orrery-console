"""Applying scheduled changes at their time (FR-ADM-01, FR-OPS-04).

A change waits as "scheduled" until its apply_at. apply_due_changes() applies every change
that is due, oldest first, each in its own transaction:
- schedule: the stored blocks become the operator's schedule through the provider
  (create_schedule), in effect from the local date of apply_at in the region;
- service_areas: the stored areas are created and updated through the provider
  (upsert_service_area), each audited like an import (actor: who registered the change).
The change becomes "applied" (applied_at = when it was applied) or, if the provider refuses
it (e.g. a vehicle was moved to another operator in the meantime), "failed" with the first
error code in `failure`. Either way an audit entry "apply" records it; it has no actor (the
console applied it), and the change's own created_by is kept on the row.

A change that was due while the console was not running is applied when it starts again.
One lock makes sure a change is never applied twice when two checks overlap (the console
runs as one process, D-113).
"""

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.area_rules import audit_area
from app.api.schedule_upload import schedule_in
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.admin import SchedulePreview
from app.schemas.enums import AuditAction, Role, ScheduledChangeStatus, ScheduledChangeType
from app.schemas.network import AreaImportItem
from app.schemas.query import Actor, RegionScope
from app.store.audit import write_audit
from app.store.models import ScheduledChangeRow

logger = logging.getLogger("orrery.changes")

AUDIT_ENTITY = "scheduled_change"
_APPLYING = asyncio.Lock()


async def _apply_schedule(
    provider: DispatchProvider, scope: RegionScope, row: ScheduledChangeRow, actor: Actor
) -> None:
    regions = await provider.list_regions(scope)
    if not regions:
        raise NotFoundError("region", row.region_id)
    local_day = row.apply_at.astimezone(ZoneInfo(regions[0].timezone)).date()
    preview = SchedulePreview.model_validate(row.payload)
    await provider.create_schedule(scope, schedule_in(preview, local_day), actor)


async def _apply_areas(
    db: AsyncSession,
    provider: DispatchProvider,
    scope: RegionScope,
    row: ScheduledChangeRow,
) -> None:
    items = [AreaImportItem.model_validate(item) for item in row.payload["items"]]
    for item in items:  # an area to update must still be there (else not_found)
        before = await provider.get_service_area(scope, item.area_id) if item.area_id else None
        after = await provider.upsert_service_area(scope, item.area, item.area_id)
        await audit_area(db, row.created_by or "", before, after)


async def apply_change(
    db: AsyncSession, provider: DispatchProvider, row: ScheduledChangeRow, now: datetime
) -> None:
    """Apply one change now and record how it went (the caller commits)."""
    scope = RegionScope(region_ids=frozenset({row.region_id}))
    actor = Actor(user_id=row.created_by or "system", role=Role.ADMIN)
    failure: str | None = None
    try:
        if row.change_type == ScheduledChangeType.SCHEDULE:
            await _apply_schedule(provider, scope, row, actor)
        elif row.change_type == ScheduledChangeType.SERVICE_AREAS:
            await _apply_areas(db, provider, scope, row)
        else:
            failure = "change_type"
    except ProviderValidationError as exc:
        failure = exc.errors[0].code if exc.errors and exc.errors[0].code else "invalid"
    except NotFoundError:
        failure = "not_found"
    except Exception:  # a broken change must not stop the others
        logger.exception("scheduled_change_failed", extra={"change": row.id})
        failure = "error"
    row.status = (
        ScheduledChangeStatus.FAILED.value if failure else ScheduledChangeStatus.APPLIED.value
    )
    row.applied_at = now
    row.failure = failure
    row.updated_at = now
    await write_audit(
        db,
        action=AuditAction.APPLY,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=None,
        region_id=row.region_id,
        before={"status": ScheduledChangeStatus.SCHEDULED.value},
        after={"status": row.status, "failure": failure},
    )
    logger.info(
        "scheduled_change_applied",
        extra={"change": row.id, "type": row.change_type, "failure": failure},
    )


async def apply_due_changes(
    sessionmaker: async_sessionmaker[AsyncSession], provider: DispatchProvider, now: datetime
) -> int:
    """Apply every change due at `now`; returns how many were applied or failed."""
    async with _APPLYING:
        async with sessionmaker() as db:
            due = (
                await db.scalars(
                    select(ScheduledChangeRow.id)
                    .where(
                        ScheduledChangeRow.status == ScheduledChangeStatus.SCHEDULED.value,
                        ScheduledChangeRow.apply_at <= now,
                    )
                    .order_by(ScheduledChangeRow.apply_at, ScheduledChangeRow.created_at)
                )
            ).all()
        applied = 0
        for change_id in due:
            async with sessionmaker() as db:
                row = await db.get(ScheduledChangeRow, change_id)
                if row is None or row.status != ScheduledChangeStatus.SCHEDULED.value:
                    continue  # deleted in the meantime
                await apply_change(db, provider, row, now)
                await db.commit()
                applied += 1
        return applied
