"""Fleet > Operators (requirements 7.2, FR-FLEET-07..09, NFR-SEC-05).

    GET   /operators                 fleet.view    list: q (name), sort name | registered_at
    GET   /operators/export          fleet.export  the same list as .xlsx (FR-FLEET-09)
    GET   /operators/{id}            fleet.view
    POST  /operators                 fleet.create  201 + the stored operator (not for
                                                   operator accounts: they edit their own)
    PATCH /operators/{id}            fleet.edit    only the fields sent change
    PUT   /operators/{id}/license    fleet.edit    upload the licence file (PDF/JPG/PNG, 5 MB)
    GET   /operators/{id}/license    fleet.view    download the licence file

Operator accounts see and edit only their own operator (the provider answers 404 for the
rest, D-033). Phone numbers are masked unless the user has pii.reveal (NFR-PRIV-02).
Every change is audited, only when something changed (D-039). The licence file itself is
kept by the console (app/store/files.py); the operator stores its reference.
"""

from http import HTTPStatus

from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.db import get_session
from app.core.errors import ForbiddenError
from app.core.masking import mask_phone
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import text
from app.export.xlsx import (
    Column,
    build_workbook,
    collect_rows,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction
from app.schemas.fleet import Operator, OperatorDetails, OperatorIn, OperatorUpdate
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit
from app.store.files import (
    KINDS,
    MAX_UPLOAD_MB,
    delete_upload,
    download_response,
    open_upload,
    read_upload,
    save_upload,
)

router = APIRouter(tags=["fleet"])

OPERATOR_SORT_FIELDS = ("name", "registered_at")
OPERATOR_SEARCH_FIELDS = ("name",)
DETAIL_FIELDS = set(OperatorDetails.model_fields)
# Documents the licence download in OpenAPI (the generated client then reads it as a file).
LICENSE_RESPONSE: dict[int | str, dict[str, object]] = {
    200: {"content": {kind.media_type: {} for kind in KINDS}, "description": "The licence file"}
}


async def _not_an_operator_account(scope: RegionScope = Depends(get_region_scope)) -> None:
    """Operator accounts edit their own operator but cannot add others (403, before the body
    is checked)."""
    if scope.operator_id is not None:
        raise ForbiddenError("Operator accounts can edit their own operator but not add others")


def _shown(operator: Operator, user: CurrentUser) -> Operator:
    """The operator as this user may see it: phone masked without pii.reveal."""
    if user.can(Module.PII, Action.REVEAL):
        return operator
    return operator.model_copy(update={"phone": mask_phone(operator.phone)})


# ---------------------------------------------------------------- reads


@router.get("/operators", response_model=Page[Operator], summary="Operators")
async def list_operators(
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    query: Query = Depends(
        list_params(sort_fields=OPERATOR_SORT_FIELDS, q_fields=OPERATOR_SEARCH_FIELDS)
    ),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Operator]:
    """By name; operator accounts get only their own operator."""
    page = await provider.list_operators(scope, query)
    return page.model_copy(update={"items": [_shown(item, user) for item in page.items]})


@router.get(
    "/operators/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Operators as an Excel file",
)
async def export_operators(
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=OPERATOR_SORT_FIELDS, q_fields=OPERATOR_SEARCH_FIELDS)
    ),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered, sorted list (FR-FLEET-07 columns); phones masked without pii.reveal."""
    operators = await collect_rows(lambda q: provider.list_operators(scope, q), query)
    attached = text(locale, "license.attached")
    columns: list[Column[tuple[int, Operator]]] = [
        Column("col.no", lambda row: row[0], width=6),
        Column("col.operator_name", lambda row: row[1].name, width=24),
        Column("col.address", lambda row: row[1].address, width=36),
        Column("col.phone", lambda row: row[1].phone, pii="phone", width=16),
        Column("col.business_reg_no", lambda row: row[1].business_reg_no, width=18),
        Column("col.license", lambda row: attached if row[1].license_file_url else "", width=12),
        Column("col.registered_at", lambda row: row[1].registered_at, width=18),
    ]
    content = build_workbook(
        columns,
        list(enumerate(operators, start=1)),
        locale=locale,
        timezone=region.timezone,
        reveal_pii=user.can(Module.PII, Action.REVEAL),
        sheet_title="sheet.operators",
    )
    return xlsx_response(content, export_filename("operators", region.code, region.timezone))


@router.get("/operators/{operator_id}", response_model=Operator, summary="One operator")
async def get_operator(
    operator_id: str,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Operator:
    return _shown(await provider.get_operator(scope, operator_id), user)


@router.get(
    "/operators/{operator_id}/license",
    response_class=Response,
    responses=LICENSE_RESPONSE,
    summary="Download an operator's licence file",
)
async def get_operator_license(
    operator_id: str,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """404 when the operator has no licence file (or may not be seen)."""
    operator = await provider.get_operator(scope, operator_id)
    stored = open_upload(operator.license_file_url)
    if stored is None:
        raise NotFoundError("license", operator_id)
    return download_response(stored, f"license_{operator.name}")


# ---------------------------------------------------------------- writes


@router.post(
    "/operators",
    response_model=Operator,
    status_code=HTTPStatus.CREATED,
    summary="Register an operator",
)
async def create_operator(
    body: OperatorDetails,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    _: None = Depends(_not_an_operator_account),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Operator:
    """New operators are active and have no licence file until one is uploaded."""
    operator = await provider.upsert_operator(scope, OperatorIn(**body.model_dump()))
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity="operator",
        entity_id=operator.id,
        actor_user_id=user.id,
        region_id=operator.region_id,
        after=operator.model_dump(),
    )
    await db.commit()
    return _shown(operator, user)


@router.patch("/operators/{operator_id}", response_model=Operator, summary="Edit an operator")
async def update_operator(
    operator_id: str,
    body: OperatorUpdate,
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Operator:
    """Fields left out keep their value; the result is checked like a new operator."""
    before = await provider.get_operator(scope, operator_id)
    stored = before.model_dump(include=DETAIL_FIELDS)
    try:
        merged = OperatorDetails.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    data = OperatorIn(**merged.model_dump(), license_file_url=before.license_file_url)
    after = await provider.upsert_operator(scope, data, operator_id)
    await _audit_change(db, user, before, after)
    return _shown(after, user)


@router.put(
    "/operators/{operator_id}/license",
    response_model=Operator,
    summary="Upload an operator's licence file",
)
async def upload_operator_license(
    operator_id: str,
    file: UploadFile = File(description=f"PDF, JPG or PNG, at most {MAX_UPLOAD_MB} MB"),
    user: CurrentUser = Depends(require_permission(Module.FLEET, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Operator:
    """Replaces any earlier licence file (the old file is deleted)."""
    before = await provider.get_operator(scope, operator_id)
    content, kind = await read_upload(file)
    reference = save_upload(content, kind)
    data = OperatorIn(**before.model_dump(include=DETAIL_FIELDS), license_file_url=reference)
    try:
        after = await provider.upsert_operator(scope, data, operator_id)
    except Exception:
        delete_upload(reference)  # nothing points at the new file
        raise
    delete_upload(before.license_file_url)
    await _audit_change(db, user, before, after)
    return _shown(after, user)


async def _audit_change(
    db: AsyncSession, user: CurrentUser, before: Operator, after: Operator
) -> None:
    """Audit an update, only if something actually changed."""
    old, new = before.model_dump(), after.model_dump()
    ignored = {"created_at", "updated_at"}
    if {k: v for k, v in old.items() if k not in ignored} == {
        k: v for k, v in new.items() if k not in ignored
    }:
        return
    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="operator",
        entity_id=after.id,
        actor_user_id=user.id,
        region_id=after.region_id,
        before=old,
        after=new,
    )
    await db.commit()
