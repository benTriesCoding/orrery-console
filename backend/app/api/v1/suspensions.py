"""Administration > Service suspensions (FR-ADM-02/03): planned pauses of service.

    GET   /suspensions            administration.view    list: status (planned | active |
                                                         ended), inactive_type, scope_type,
                                                         q (title), sort date_from |
                                                         created_at
    GET   /suspensions/in-effect  dashboard.view         those in effect right now, for the
                                                         live dashboard (FR-ADM-03)
    GET   /suspensions/{id}       administration.view
    POST  /suspensions            administration.create  201 + the stored suspension
    PATCH /suspensions/{id}       administration.edit    only the fields sent change

A suspension pauses service (both booking types, or only on-demand or reservation calls) in
the whole region or at some service areas, stops or vehicles, from date_from to date_to (the
region's calendar), on some weekdays and within a time window. The dispatch system respects
it, so suspensions are provider data (requirements 15 Q-3 default: operational data via the
provider). Status is derived from the region's today. Operator accounts see every
suspension of their region (the network is shared, D-072).

Rules: those of SuspensionIn.problems() (dates and times in order, targets unless the whole
region) and the provider's (targets of the region, unknown_target); a new suspension
starts today or later (date_in_past) and no suspension can be made to end before today
(date_in_past). An ended suspension is history: it cannot be edited (409). There is no
delete (FR-ADM-02 "create and edit"); a suspension no longer wanted is ended by moving
date_to to today. Writes are audited as "suspension".
"""

from datetime import date, datetime
from http import HTTPStatus
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.core.db import get_session
from app.core.errors import AppError
from app.core.permissions import Action, CurrentUser, Module
from app.providers.base import DispatchProvider
from app.providers.errors import ProviderValidationError
from app.providers.factory import get_provider
from app.schemas.admin import ServiceSuspension, SuspensionIn, SuspensionUpdate
from app.schemas.enums import (
    AuditAction,
    SuspensionInactiveType,
    SuspensionScopeType,
    SuspensionStatus,
)
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit
from app.store.users import display_names

router = APIRouter(tags=["administration"])

SORT_FIELDS = ("date_from", "created_at")
AUDIT_ENTITY = "suspension"


class SuspensionEndedError(AppError):
    """The suspension ended: it is history and stays as it was."""

    status = HTTPStatus.CONFLICT
    slug = "suspension-ended"
    title = "Ended suspensions cannot be edited"


async def _named(db: AsyncSession, items: list[ServiceSuspension]) -> list[ServiceSuspension]:
    """Fill in who registered each suspension (the console user's display name)."""
    names = await display_names(db, (item.created_by for item in items))
    return [
        item.model_copy(update={"created_by_name": names.get(item.created_by or "")})
        for item in items
    ]


def _today(region: Region) -> date:
    return datetime.now(ZoneInfo(region.timezone)).date()


@router.get("/suspensions", response_model=Page[ServiceSuspension], summary="Service suspensions")
async def list_suspensions(
    status: SuspensionStatus | None = None,
    inactive_type: SuspensionInactiveType | None = None,
    scope_type: SuspensionScopeType | None = None,
    query: Query = Depends(list_params(sort_fields=SORT_FIELDS, q_fields=("title",))),
    _: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    db: AsyncSession = Depends(get_session),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[ServiceSuspension]:
    """Default order: the latest period first, then the newest registration."""
    filtered = with_filters(
        query, status=status, inactive_type=inactive_type, scope_type=scope_type
    )
    page = await provider.list_suspensions(scope, filtered)
    return page.model_copy(update={"items": await _named(db, page.items)})


@router.get(
    "/suspensions/in-effect",
    response_model=list[ServiceSuspension],
    summary="Suspensions in effect now",
)
async def suspensions_in_effect(
    _: CurrentUser = Depends(require_permission(Module.DASHBOARD, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> list[ServiceSuspension]:
    """In effect at this moment (dates, weekdays and time window): the live dashboard greys
    the stops and vehicles they pause (FR-ADM-03)."""
    return await provider.suspensions_in_effect(scope)


@router.get(
    "/suspensions/{suspension_id}",
    response_model=ServiceSuspension,
    summary="One service suspension",
)
async def get_suspension(
    suspension_id: str,
    _: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    db: AsyncSession = Depends(get_session),
    provider: DispatchProvider = Depends(get_provider),
) -> ServiceSuspension:
    (item,) = await _named(db, [await provider.get_suspension(scope, suspension_id)])
    return item


def _date_problems(data: SuspensionIn, today: date, *, new: bool) -> list[FieldError]:
    errors = []
    if new and data.date_from < today:
        errors.append(
            FieldError(field="date_from", message="Must be today or later", code="date_in_past")
        )
    if data.date_to < today:
        errors.append(
            FieldError(field="date_to", message="Must be today or later", code="date_in_past")
        )
    return errors


async def _audit(
    db: AsyncSession,
    user: CurrentUser,
    before: ServiceSuspension | None,
    after: ServiceSuspension,
) -> None:
    """Audit a new suspension, or the fields an edit changed (nothing changed: no entry)."""
    fields = set(SuspensionIn.model_fields)
    new = after.model_dump(mode="json", include=fields)
    old = before.model_dump(mode="json", include=fields) if before is not None else None
    if old is not None and old == new:
        return
    await write_audit(
        db,
        action=AuditAction.CREATE if old is None else AuditAction.UPDATE,
        entity=AUDIT_ENTITY,
        entity_id=after.id,
        actor_user_id=user.id,
        region_id=after.region_id,
        before=old,
        after=new,
    )
    await db.commit()


@router.post(
    "/suspensions",
    response_model=ServiceSuspension,
    status_code=HTTPStatus.CREATED,
    summary="Register a service suspension",
)
async def create_suspension(
    body: SuspensionIn,
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
    provider: DispatchProvider = Depends(get_provider),
) -> ServiceSuspension:
    """The dispatch system respects it from now on (FR-ADM-02)."""
    early = _date_problems(body, _today(region), new=True)
    if early:
        raise ProviderValidationError([*early, *body.problems()])
    stored = await provider.upsert_suspension(scope, body, user.actor)
    await _audit(db, user, None, stored)
    (item,) = await _named(db, [stored])
    return item


@router.patch(
    "/suspensions/{suspension_id}",
    response_model=ServiceSuspension,
    summary="Edit a service suspension",
)
async def update_suspension(
    suspension_id: str,
    body: SuspensionUpdate,
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
    provider: DispatchProvider = Depends(get_provider),
) -> ServiceSuspension:
    """Fields left out keep their value; the result is checked like a new suspension, except
    that an active one may have started before today. Ended ones cannot change (409)."""
    before = await provider.get_suspension(scope, suspension_id)
    if before.status == SuspensionStatus.ENDED:
        raise SuspensionEndedError()
    stored = before.model_dump(include=set(SuspensionIn.model_fields))
    try:
        merged = SuspensionIn.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    early = _date_problems(merged, _today(region), new=merged.date_from != before.date_from)
    if early:
        raise ProviderValidationError([*early, *merged.problems()])
    after = await provider.upsert_suspension(scope, merged, user.actor, suspension_id)
    await _audit(db, user, before, after)
    (item,) = await _named(db, [after])
    return item
