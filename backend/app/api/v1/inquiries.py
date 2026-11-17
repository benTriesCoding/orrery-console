"""Customer center > Inquiries (FR-CS-04; requirements 8.1: admin V E X, region V, counselor V E).

    GET /inquiries               customer_center.view    type, status (pending | answered),
                                                         date_from/date_to (received), q +
                                                         q_field (title | passenger); newest
                                                         first
    GET /inquiries/export        customer_center.export  the same list as .xlsx
    GET /inquiries/{id}          customer_center.view    one inquiry with its answer
    PUT /inquiries/{id}/answer   customer_center.edit    store or replace the answer

Riders send inquiries through the app; in the demo the simulation writes a few a day (D-127).
An answer records who answered and when; answering again replaces the answer and records
the new author. Answers are audited without their text, which may hold personal details
(NFR-PRIV-03); "Answered by" shows the user's display name from the console store.
"""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.api.listing import (
    DateRange,
    current_region,
    date_range_params,
    list_params,
    with_filters,
    with_period,
)
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.db import get_session
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import value_text
from app.export.xlsx import (
    Column,
    build_workbook,
    collect_rows,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction, InquiryStatus, InquiryType
from app.schemas.query import Actor, Page, Query, RegionScope
from app.schemas.region import Region
from app.schemas.riders import Inquiry, InquiryAnswerIn
from app.store.audit import write_audit
from app.store.users import display_names

router = APIRouter(tags=["customer center"])

INQUIRY_SEARCH_FIELDS = ("title", "passenger")
INQUIRY_SORT_FIELDS = ("created_at",)


async def with_names(db: AsyncSession, inquiries: list[Inquiry]) -> list[Inquiry]:
    """The inquiries with the answering user's display name."""
    names = await display_names(db, (inquiry.answered_by for inquiry in inquiries))
    return [
        inquiry.model_copy(update={"answered_by_name": names.get(inquiry.answered_by or "")})
        for inquiry in inquiries
    ]


def _inquiry_query(
    query: Query,
    dates: DateRange,
    region: Region,
    type: InquiryType | None,
    status: InquiryStatus | None,
) -> Query:
    return with_period(with_filters(query, type=type, status=status), dates, region)


@router.get("/inquiries", response_model=Page[Inquiry], summary="Inquiries")
async def list_inquiries(
    type: InquiryType | None = None,
    status: InquiryStatus | None = None,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=INQUIRY_SORT_FIELDS, q_fields=INQUIRY_SEARCH_FIELDS)
    ),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Page[Inquiry]:
    """Newest first, with the rider's public ID and who answered."""
    page = await provider.list_inquiries(scope, _inquiry_query(query, dates, region, type, status))
    return page.model_copy(update={"items": await with_names(db, page.items)})


@router.get(
    "/inquiries/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Inquiries as an Excel file",
)
async def export_inquiries(
    type: InquiryType | None = None,
    status: InquiryStatus | None = None,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=INQUIRY_SORT_FIELDS, q_fields=INQUIRY_SEARCH_FIELDS)
    ),
    dates: DateRange = Depends(date_range_params),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Response:
    """The FR-CS-04 columns plus when and by whom each was answered (no message texts)."""
    inquiries = await with_names(
        db,
        await collect_rows(
            lambda q: provider.list_inquiries(scope, q),
            _inquiry_query(query, dates, region, type, status),
        ),
    )
    columns: list[Column[tuple[int, Inquiry]]] = [
        Column("col.no", lambda row: row[0], width=7),
        Column("col.received_at", lambda row: row[1].created_at, width=18),
        Column("col.passenger_id", lambda row: row[1].passenger_public_id, width=12),
        Column(
            "col.inquiry_type",
            lambda row: value_text(locale, "inquiry_type", row[1].type),
            width=12,
        ),
        Column("col.title", lambda row: row[1].title, width=36),
        Column(
            "col.status", lambda row: value_text(locale, "inquiry_status", row[1].status), width=12
        ),
        Column("col.answered_at", lambda row: row[1].answered_at, width=18),
        Column("col.answered_by", lambda row: row[1].answered_by_name, width=18),
    ]
    content = build_workbook(
        columns,
        list(enumerate(inquiries, start=1)),
        locale=locale,
        timezone=region.timezone,
        sheet_title="sheet.inquiries",
    )
    return xlsx_response(content, export_filename("inquiries", region.code, region.timezone))


@router.get("/inquiries/{inquiry_id}", response_model=Inquiry, summary="One inquiry")
async def get_inquiry(
    inquiry_id: str,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Inquiry:
    (inquiry,) = await with_names(db, [await provider.get_inquiry(scope, inquiry_id)])
    return inquiry


@router.put("/inquiries/{inquiry_id}/answer", response_model=Inquiry, summary="Answer an inquiry")
async def answer_inquiry(
    inquiry_id: str,
    body: InquiryAnswerIn,
    user: CurrentUser = Depends(require_permission(Module.CUSTOMER_CENTER, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Inquiry:
    """Saving again replaces the answer and its author (both audited)."""
    before = await provider.get_inquiry(scope, inquiry_id)
    after = await provider.answer_inquiry(
        scope, inquiry_id, body.answer.strip(), Actor(user_id=user.id, role=user.role)
    )
    fields = {"status", "answer", "answered_by"}
    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="inquiry",
        entity_id=after.id,
        actor_user_id=user.id,
        region_id=after.region_id,
        before=before.model_dump(include=fields),
        after=after.model_dump(include=fields),
        redact=("answer",),
    )
    await db.commit()
    (inquiry,) = await with_names(db, [after])
    return inquiry
