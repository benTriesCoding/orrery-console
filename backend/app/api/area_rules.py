"""Rules every saved service area follows, whichever way it is saved (the drawer, an import,
and from 11.5 a scheduled change), and its audit entries (FR-MAP-01..03).

Names: app/api/localized_names.py (name_problem). Geometry: app/core/geometry.py.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.localized_names import name_problem
from app.schemas.enums import AuditAction
from app.schemas.network import ServiceArea, ServiceAreaIn
from app.store.audit import write_audit

__all__ = ["AREA_AUDIT_ENTITY", "audit_area", "name_problem"]

AREA_AUDIT_ENTITY = "service_area"


async def audit_area(
    db: AsyncSession, actor_user_id: str, before: ServiceArea | None, after: ServiceArea
) -> bool:
    """Audit a new area, or the fields an edit changed; True if an entry was written.

    Ticking or unticking "show on map" alone is a status change; an edit that changed
    nothing writes no entry. The caller commits.
    """
    fields = set(ServiceAreaIn.model_fields)
    new = after.model_dump(include=fields)
    if before is None:
        await write_audit(
            db,
            action=AuditAction.CREATE,
            entity=AREA_AUDIT_ENTITY,
            entity_id=after.id,
            actor_user_id=actor_user_id,
            region_id=after.region_id,
            after=new,
        )
        return True
    old = before.model_dump(include=fields)
    changed = {key for key in fields if old[key] != new[key]}
    if not changed:
        return False
    await write_audit(
        db,
        action=AuditAction.STATUS_CHANGE if changed == {"visible_on_map"} else AuditAction.UPDATE,
        entity=AREA_AUDIT_ENTITY,
        entity_id=after.id,
        actor_user_id=actor_user_id,
        region_id=after.region_id,
        before=old,
        after=new,
    )
    return True
