"""Administration > Scheduled changes (FR-ADM-01, FR-OPS-04): files applied at a set time.

    GET    /scheduled-changes       administration.view    list: stage (scheduled | applied,
                                                           the latter with failed ones),
                                                           change_type, q (file name or
                                                           reason), sort apply_at | created_at
    GET    /scheduled-changes/{id}  administration.view    with what it holds
    POST   /scheduled-changes       administration.create  multipart: change_type, file,
                                                           apply_at, reason (and operator_id
                                                           for a schedule)
    DELETE /scheduled-changes/{id}  administration.delete  only while scheduled (409)
    POST   /scheduled-changes/bulk  administration.delete  {action: delete, ids}

The file is checked when the change is registered, exactly as for its preview, and what it
holds is stored with the change; at apply_at the console applies it (app/admin/apply.py) and
the change becomes applied or failed. Types offered: schedule (the .xlsx template; also
needs operations.edit, FR-OPS-04) and service_areas (a GeoJSON file as for the import,
D-164; also needs map.create and map.edit). Changes are console data (requirements 15 Q-3 default),
scoped by region; operator accounts see their own operator's schedules and every
service-area change (the network is shared, D-072).

Rules: apply_at in the future (apply_in_past) and at most 366 days ahead (apply_too_late);
a reason of 1-500 characters. Registering and deleting are audited as scheduled_change.
"""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import PurePath
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import AwareDatetime
from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.apply import AUDIT_ENTITY
from app.api.area_import import prepare_import
from app.api.deps import get_region_scope, require_permission
from app.api.listing import ListParamError, current_region, list_params
from app.api.schedule_upload import check_schedule_file
from app.core.area_files import MAX_FILE_BYTES as MAX_AREA_FILE_BYTES
from app.core.area_files import AreaFileError, read_features
from app.core.db import get_session, new_id, utcnow
from app.core.errors import AppError, ForbiddenError
from app.core.permissions import Action, CurrentUser, Module
from app.export.xlsx import collect_rows
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError, ProviderValidationError
from app.providers.factory import get_provider
from app.schemas.admin import (
    ChangeBulkIn,
    ChangeSummary,
    ScheduledChange,
    ScheduledChangeDetail,
    SchedulePreview,
)
from app.schemas.enums import (
    AuditAction,
    ScheduledChangeStatus,
    ScheduledChangeType,
    SortDirection,
)
from app.schemas.network import AreaImportItem
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit
from app.store.models import ScheduledChangeRow
from app.store.scheduled_changes import change_schema
from app.store.users import display_names

router = APIRouter(tags=["administration"])

MAX_AHEAD = timedelta(days=366)
MAX_REASON = 500
STAGES = ("scheduled", "applied")
CHANGE_SORT = {"apply_at": ScheduledChangeRow.apply_at, "created_at": ScheduledChangeRow.created_at}


class ChangeConflictError(AppError):
    """The change was already applied (or failed): it is history and stays."""

    status = HTTPStatus.CONFLICT
    slug = "change-applied"
    title = "Only scheduled changes can be deleted"


# ---------------------------------------------------------------- reading


def _visible(statement: Select[Any], region_id: str, user: CurrentUser) -> Select[Any]:
    """The region's changes; operator accounts: their own operator's and network changes."""
    statement = statement.where(ScheduledChangeRow.region_id == region_id)
    if user.operator_id is not None:
        statement = statement.where(
            or_(
                ScheduledChangeRow.operator_id.is_(None),
                ScheduledChangeRow.operator_id == user.operator_id,
            )
        )
    return statement


async def _row(
    db: AsyncSession, region: Region, user: CurrentUser, change_id: str
) -> ScheduledChangeRow:
    row = await db.scalar(
        _visible(select(ScheduledChangeRow), region.id, user).where(
            ScheduledChangeRow.id == change_id
        )
    )
    if row is None:
        raise NotFoundError("scheduled_change", change_id)
    return row


@router.get("/scheduled-changes", response_model=Page[ScheduledChange], summary="Scheduled changes")
async def list_scheduled_changes(
    stage: str | None = None,
    change_type: ScheduledChangeType | None = None,
    query: Query = Depends(
        list_params(sort_fields=tuple(CHANGE_SORT), q_fields=("file_name", "reason"))
    ),
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.VIEW)),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> Page[ScheduledChange]:
    """Default order: the next to apply first while scheduled; otherwise the latest first."""
    if stage is not None and stage not in STAGES:
        raise ListParamError.for_field("stage", "Use scheduled or applied", "enum")
    statement = _visible(select(ScheduledChangeRow), region.id, user)
    if stage == "scheduled":
        statement = statement.where(
            ScheduledChangeRow.status == ScheduledChangeStatus.SCHEDULED.value
        )
    elif stage == "applied":
        statement = statement.where(
            ScheduledChangeRow.status != ScheduledChangeStatus.SCHEDULED.value
        )
    if change_type is not None:
        statement = statement.where(ScheduledChangeRow.change_type == change_type.value)
    if query.q:
        text = f"%{query.q.lower()}%"
        columns = {
            "file_name": func.lower(ScheduledChangeRow.file_name).like(text),
            "reason": func.lower(ScheduledChangeRow.reason).like(text),
        }
        statement = statement.where(
            columns[query.q_field] if query.q_field in columns else or_(*columns.values())
        )
    order = [
        CHANGE_SORT[spec.field].desc()
        if spec.direction == SortDirection.DESC
        else CHANGE_SORT[spec.field]
        for spec in query.sort
    ]
    default = (
        ScheduledChangeRow.apply_at if stage == "scheduled" else ScheduledChangeRow.apply_at.desc()
    )
    total = await db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = (
        await db.scalars(
            statement.order_by(*order, default, ScheduledChangeRow.id)
            .offset(query.offset)
            .limit(query.page_size)
        )
    ).all()
    names = await display_names(db, (row.created_by for row in rows))
    return Page[ScheduledChange](
        items=[change_schema(row, names) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/scheduled-changes/{change_id}",
    response_model=ScheduledChangeDetail,
    summary="One scheduled change with what it holds",
)
async def get_scheduled_change(
    change_id: str,
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.VIEW)),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ScheduledChangeDetail:
    row = await _row(db, region, user, change_id)
    names = await display_names(db, [row.created_by])
    detail = ScheduledChangeDetail(**change_schema(row, names).model_dump())
    if row.change_type == ScheduledChangeType.SCHEDULE:
        detail.schedule = SchedulePreview.model_validate(row.payload)
    elif row.change_type == ScheduledChangeType.SERVICE_AREAS:
        detail.areas = [AreaImportItem.model_validate(item) for item in row.payload["items"]]
    return detail


# ---------------------------------------------------------------- registering


def _check_when_and_why(apply_at: datetime, reason: str) -> list[FieldError]:
    errors = []
    now = datetime.now(UTC)
    if apply_at <= now:
        errors.append(
            FieldError(field="apply_at", message="Must be in the future", code="apply_in_past")
        )
    elif apply_at > now + MAX_AHEAD:
        errors.append(
            FieldError(
                field="apply_at",
                message="At most 366 days ahead",
                code="apply_too_late",
                params={"days": MAX_AHEAD.days},
            )
        )
    if not reason:
        errors.append(FieldError(field="reason", message="Required", code="missing"))
    elif len(reason) > MAX_REASON:
        errors.append(
            FieldError(
                field="reason",
                message="Too long",
                code="string_too_long",
                params={"max_length": MAX_REASON},
            )
        )
    return errors


async def _schedule_content(
    user: CurrentUser,
    provider: DispatchProvider,
    scope: RegionScope,
    operator_id: str | None,
    file: UploadFile,
    errors: list[FieldError],
) -> tuple[str, dict[str, Any], ChangeSummary]:
    if not user.can(Module.OPERATIONS, Action.EDIT):
        raise ForbiddenError("Requires the operations.edit permission")
    if not operator_id:
        raise ProviderValidationError(
            [FieldError(field="operator_id", message="Required", code="missing"), *errors]
        )
    try:
        preview = await check_schedule_file(provider, scope, operator_id, file)
    except ProviderValidationError as exc:  # the file's problems and the form's together
        raise ProviderValidationError([*errors, *exc.errors]) from exc
    operator = await provider.get_operator(scope, operator_id)
    summary = ChangeSummary(
        operator_id=operator.id,
        operator_name=operator.name,
        blocks=len(preview.blocks),
        vehicles=preview.vehicles,
    )
    return preview.file_name, preview.model_dump(mode="json"), summary


async def _area_content(
    user: CurrentUser,
    provider: DispatchProvider,
    scope: RegionScope,
    region: Region,
    file: UploadFile,
    errors: list[FieldError],
) -> tuple[str, dict[str, Any], ChangeSummary]:
    if not (user.can(Module.MAP, Action.CREATE) and user.can(Module.MAP, Action.EDIT)):
        raise ForbiddenError("Requires the map.create and map.edit permissions")
    content = await file.read(MAX_AREA_FILE_BYTES + 1)
    file_name = PurePath(file.filename or "areas.geojson").name
    try:
        features = read_features(content)
    except AreaFileError as exc:
        raise ProviderValidationError([*errors, exc.error]) from exc
    existing = {
        area.id: area
        for area in await collect_rows(lambda q: provider.list_service_areas(scope, q), Query())
    }
    try:
        items = prepare_import(
            features, file_stem=PurePath(file_name).stem, region=region, existing=existing
        )
    except ProviderValidationError as exc:
        raise ProviderValidationError([*errors, *exc.errors]) from exc
    summary = ChangeSummary(
        areas_created=sum(1 for item in items if item.action == "create"),
        areas_updated=sum(1 for item in items if item.action == "update"),
    )
    return file_name, {"items": [item.model_dump(mode="json") for item in items]}, summary


@router.post(
    "/scheduled-changes",
    response_model=ScheduledChange,
    status_code=HTTPStatus.CREATED,
    summary="Register a scheduled change",
)
async def create_scheduled_change(
    change_type: ScheduledChangeType = Form(),
    apply_at: AwareDatetime = Form(description="When to apply it (ISO 8601 with offset)"),
    reason: str = Form(default=""),
    operator_id: str | None = Form(default=None, description="For a schedule: whose"),
    file: UploadFile = File(description="The file to apply"),
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> ScheduledChange:
    """The file is checked like its preview; nothing is applied before apply_at."""
    reason = reason.strip()
    errors = _check_when_and_why(apply_at, reason)
    if change_type == ScheduledChangeType.SCHEDULE:
        file_name, payload, summary = await _schedule_content(
            user, provider, scope, operator_id, file, errors
        )
    elif change_type == ScheduledChangeType.SERVICE_AREAS:
        file_name, payload, summary = await _area_content(
            user, provider, scope, region, file, errors
        )
    else:
        raise ProviderValidationError(
            [FieldError(field="change_type", message="Not offered", code="enum"), *errors]
        )
    if errors:
        raise ProviderValidationError(errors)
    now = utcnow()
    row = ScheduledChangeRow(
        id=new_id(),
        region_id=region.id,
        operator_id=summary.operator_id,
        change_type=change_type.value,
        file_name=file_name,
        apply_at=apply_at.astimezone(UTC),
        reason=reason,
        status=ScheduledChangeStatus.SCHEDULED.value,
        created_by=user.id,
        summary=summary.model_dump(mode="json", exclude_none=True),
        payload=payload,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    await db.flush()
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=user.id,
        region_id=row.region_id,
        after=_audited(row),
    )
    await db.commit()
    return change_schema(row, await display_names(db, [user.id]))


def _audited(row: ScheduledChangeRow) -> dict[str, Any]:
    return {
        "change_type": row.change_type,
        "file_name": row.file_name,
        "apply_at": row.apply_at,
        "reason": row.reason,
        "summary": row.summary,
    }


# ---------------------------------------------------------------- deleting


async def _delete(db: AsyncSession, user: CurrentUser, rows: list[ScheduledChangeRow]) -> None:
    """Delete scheduled changes (409 if one was applied or failed) with their audit entries."""
    if any(row.status != ScheduledChangeStatus.SCHEDULED.value for row in rows):
        raise ChangeConflictError("Applied and failed changes are kept as history")
    for row in rows:
        await write_audit(
            db,
            action=AuditAction.DELETE,
            entity=AUDIT_ENTITY,
            entity_id=row.id,
            actor_user_id=user.id,
            region_id=row.region_id,
            before=_audited(row),
        )
        await db.delete(row)
    await db.commit()


@router.delete(
    "/scheduled-changes/{change_id}",
    status_code=HTTPStatus.NO_CONTENT,
    response_class=Response,
    summary="Delete a scheduled change",
)
async def delete_scheduled_change(
    change_id: str,
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.DELETE)),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """Only while it is still scheduled; once applied or failed it stays (409)."""
    await _delete(db, user, [await _row(db, region, user, change_id)])
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post(
    "/scheduled-changes/bulk",
    response_model=dict[str, int],
    summary="Delete the checked scheduled changes",
)
async def bulk_scheduled_changes(
    body: ChangeBulkIn,
    user: CurrentUser = Depends(require_permission(Module.ADMINISTRATION, Action.DELETE)),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """All or nothing: every ID must be a change of the region (404) that is still scheduled
    (409). The answer says how many were deleted: {"deleted": n}."""
    rows = [await _row(db, region, user, change_id) for change_id in body.ids]
    await _delete(db, user, rows)
    return {"deleted": len(rows)}
