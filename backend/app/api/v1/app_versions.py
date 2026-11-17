"""App content > App versions (FR-APP-04; requirements 8.1: admin V E, region V, others no access).

    GET  /app-versions           app_content.view    app (rider | driver), platform (android |
                                                     ios), q + q_field (version_name); sort
                                                     released_at | version_code; newest first
    GET  /app-versions/current   app_content.view    the latest version of each app and
                                                     platform (its minimum required code is
                                                     the one in force)
    GET  /app-versions/{id}      app_content.view
    POST /app-versions           app_content.create  201

Versions are registered, never edited or deleted (FR-APP-04 "create"; D-156). A new
version's code must be higher than every earlier code of the same app and platform (422
version_code_not_higher {latest}); its minimum required code at most its own code; its
download link https. Console data, scoped by region like app content (D-145). Registering
is audited as app_version (the release notes only as changed).
"""

from http import HTTPStatus

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.core.db import get_session
from app.core.errors import AppError
from app.core.permissions import Action, CurrentUser, Module
from app.schemas.content import AppVersion, AppVersionIn
from app.schemas.enums import AppKind, AppPlatform, AuditAction
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.app_versions import (
    AUDIT_ENTITY,
    AUDIT_REDACT,
    VERSION_SEARCH_FIELDS,
    VERSION_SORT_FIELDS,
    audit_values,
    create_version,
    current_versions,
    get_version,
    latest,
    list_versions,
    to_versions,
)
from app.store.audit import write_audit

router = APIRouter(tags=["app content"])


class VersionValidationError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"


def _not_higher(latest_code: int) -> VersionValidationError:
    return VersionValidationError(
        errors=[
            FieldError(
                field="version_code",
                message=f"Must be higher than {latest_code}, the latest of this app",
                code="version_code_not_higher",
                params={"latest": latest_code},
            )
        ]
    )


@router.get("/app-versions", response_model=Page[AppVersion], summary="App versions")
async def list_app_versions(
    app: AppKind | None = None,
    platform: AppPlatform | None = None,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=VERSION_SORT_FIELDS, q_fields=VERSION_SEARCH_FIELDS)
    ),
    db: AsyncSession = Depends(get_session),
) -> Page[AppVersion]:
    query = with_filters(query, app=app, platform=platform)
    rows, total = await list_versions(db, region.id, query)
    return Page[AppVersion](
        items=await to_versions(db, rows), total=total, page=query.page, page_size=query.page_size
    )


@router.get(
    "/app-versions/current",
    response_model=list[AppVersion],
    summary="The current version of each app and platform",
)
async def current_app_versions(
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> list[AppVersion]:
    """Rider Android, rider iOS, driver Android, driver iOS; those without a version are left
    out."""
    return await to_versions(db, await current_versions(db, region.id))


@router.get("/app-versions/{version_id}", response_model=AppVersion, summary="One app version")
async def get_app_version(
    version_id: str,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> AppVersion:
    (version,) = await to_versions(db, [await get_version(db, region.id, version_id)])
    return version


@router.post(
    "/app-versions",
    response_model=AppVersion,
    status_code=HTTPStatus.CREATED,
    summary="Register an app version",
)
async def create_app_version(
    body: AppVersionIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> AppVersion:
    """Registered now (the upload date)."""
    previous = await latest(db, region.id, body.app, body.platform)
    if previous is not None and body.version_code <= previous.version_code:
        raise _not_higher(previous.version_code)
    values = body.model_dump()
    values["app"], values["platform"] = body.app.value, body.platform.value
    try:
        row = await create_version(db, region.id, values, user.id)
    except IntegrityError as exc:  # the same code registered at the same moment
        await db.rollback()
        raise _not_higher(body.version_code) from exc
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=user.id,
        region_id=region.id,
        after=audit_values(row),
        redact=AUDIT_REDACT,
    )
    await db.commit()
    (version,) = await to_versions(db, [row])
    return version
