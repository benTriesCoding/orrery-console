"""Passengers (FR-PAX-01..03).

Requirements 8.1: admin V E X, region V, counselor V E, operator none.

    GET  /passengers                passengers.view    signup_type, is_minor, date_from/date_to
                                                       (signed up), q + q_field (public_id |
                                                       nickname | phone | email), sort
                                                       signed_up_at | public_id | nickname
    GET  /passengers/export         passengers.export  the same list as .xlsx
    GET  /passengers/{id}           passengers.view    one passenger
    GET  /passengers/{id}/calls     passengers.view    the passenger's calls, newest first
    GET  /passengers/{id}/inquiries passengers.view    the passenger's inquiries, newest first
    POST /passengers/{id}/reveal    pii.reveal         the full email and phone (audited)
    POST /passengers                passengers.create  register a rider for a phone-in call
                                                       (staff_registered; 201; FR-CS-02)

Email and phone are masked in every answer here, also for users with pii.reveal: seeing them
takes a deliberate reveal of one passenger, which writes a pii_reveal audit entry with the
revealed field names (never the values; FR-PAX-02, NFR-PRIV-02, D-039). A search by phone
compares digits, so a counselor can find a caller by the number they give (FR-CS-02).
"""

from http import HTTPStatus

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
from app.api.v1.inquiries import with_names
from app.core.db import get_session
from app.core.masking import mask_email, mask_phone
from app.core.permissions import Action, CurrentUser, Module
from app.export.labels import text, value_text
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
from app.schemas.enums import AuditAction, SignupType
from app.schemas.operations import Call
from app.schemas.query import Actor, Page, Query, RegionScope
from app.schemas.region import Region
from app.schemas.riders import Inquiry, Passenger, PassengerContact, PassengerIn
from app.store.audit import write_audit

router = APIRouter(tags=["passengers"])

PASSENGER_SORT_FIELDS = ("signed_up_at", "public_id", "nickname")
PASSENGER_SEARCH_FIELDS = ("public_id", "nickname", "phone", "email")


def masked(passenger: Passenger) -> Passenger:
    """The passenger with email and phone masked (every answer of this module)."""
    return passenger.model_copy(
        update={"email": mask_email(passenger.email), "phone": mask_phone(passenger.phone)}
    )


def _passenger_query(
    query: Query,
    dates: DateRange,
    region: Region,
    signup_type: SignupType | None,
    is_minor: bool | None,
) -> Query:
    filtered = with_filters(query, signup_type=signup_type, is_minor=is_minor)
    return with_period(filtered, dates, region)


@router.get("/passengers", response_model=Page[Passenger], summary="Passengers")
async def list_passengers(
    signup_type: SignupType | None = None,
    is_minor: bool | None = None,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=PASSENGER_SORT_FIELDS, q_fields=PASSENGER_SEARCH_FIELDS)
    ),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Passenger]:
    """Newest sign-up first; email and phone masked."""
    page = await provider.list_passengers(
        scope, _passenger_query(query, dates, region, signup_type, is_minor)
    )
    return page.model_copy(update={"items": [masked(item) for item in page.items]})


@router.get(
    "/passengers/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="Passengers as an Excel file",
)
async def export_passengers(
    signup_type: SignupType | None = None,
    is_minor: bool | None = None,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    query: Query = Depends(
        list_params(sort_fields=PASSENGER_SORT_FIELDS, q_fields=PASSENGER_SEARCH_FIELDS)
    ),
    dates: DateRange = Depends(date_range_params),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The FR-PAX-01 columns; email and phone always masked (reveal is one passenger at a
    time, never a file)."""
    passengers = await collect_rows(
        lambda q: provider.list_passengers(scope, q),
        _passenger_query(query, dates, region, signup_type, is_minor),
    )
    columns: list[Column[tuple[int, Passenger]]] = [
        Column("col.no", lambda row: row[0], width=7),
        Column("col.signed_up_at", lambda row: row[1].signed_up_at, width=18),
        Column("col.passenger_id", lambda row: row[1].public_id, width=12),
        Column("col.nickname", lambda row: row[1].nickname, width=18),
        Column(
            "col.minor",
            lambda row: text(locale, "bool.true" if row[1].is_minor else "bool.false"),
            width=8,
        ),
        Column(
            "col.signup_type",
            lambda row: value_text(locale, "signup_type", row[1].signup_type),
            width=18,
        ),
        Column("col.email", lambda row: row[1].email, pii="email", width=26),
        Column("col.phone", lambda row: row[1].phone, pii="phone", width=16),
    ]
    content = build_workbook(
        columns,
        list(enumerate(passengers, start=1)),
        locale=locale,
        timezone=region.timezone,
        reveal_pii=False,
        sheet_title="sheet.passengers",
    )
    return xlsx_response(content, export_filename("passengers", region.code, region.timezone))


@router.get("/passengers/{passenger_id}", response_model=Passenger, summary="One passenger")
async def get_passenger(
    passenger_id: str,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Passenger:
    return masked(await provider.get_passenger(scope, passenger_id))


@router.get(
    "/passengers/{passenger_id}/calls",
    response_model=Page[Call],
    summary="A passenger's calls",
)
async def list_passenger_calls(
    passenger_id: str,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    query: Query = Depends(list_params(sort_fields=(), q_fields=())),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[Call]:
    """Newest first, with their labels (FR-PAX-03); 404 for an unknown passenger."""
    passenger = await provider.get_passenger(scope, passenger_id)
    return await provider.list_calls(scope, with_filters(query, passenger_id=passenger.id))


@router.get(
    "/passengers/{passenger_id}/inquiries",
    response_model=Page[Inquiry],
    summary="A passenger's inquiries",
)
async def list_passenger_inquiries(
    passenger_id: str,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    query: Query = Depends(list_params(sort_fields=(), q_fields=())),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Page[Inquiry]:
    """Newest first, with who answered (FR-PAX-03); 404 for an unknown passenger."""
    passenger = await provider.get_passenger(scope, passenger_id)
    page = await provider.list_inquiries(scope, with_filters(query, passenger_id=passenger.id))
    return page.model_copy(update={"items": await with_names(db, page.items)})


@router.post(
    "/passengers/{passenger_id}/reveal",
    response_model=PassengerContact,
    summary="Show a passenger's full contact details",
)
async def reveal_contact(
    passenger_id: str,
    user: CurrentUser = Depends(require_permission(Module.PII, Action.REVEAL)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> PassengerContact:
    """The full email and phone; each reveal is audited with the field names it showed."""
    passenger = await provider.get_passenger(scope, passenger_id)
    contact = PassengerContact(email=passenger.email, phone=passenger.phone)
    await write_audit(
        db,
        action=AuditAction.PII_REVEAL,
        entity="passenger",
        entity_id=passenger.id,
        actor_user_id=user.id,
        region_id=passenger.region_id,
        after={"fields": [name for name, value in contact.model_dump().items() if value]},
    )
    await db.commit()
    return contact


@router.post(
    "/passengers",
    response_model=Passenger,
    status_code=HTTPStatus.CREATED,
    summary="Register a passenger",
)
async def create_passenger(
    body: PassengerIn,
    user: CurrentUser = Depends(require_permission(Module.PASSENGERS, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Passenger:
    """A rider calling in who has no account yet (phone_taken: the number is registered)."""
    passenger = await provider.create_passenger(scope, body, Actor(user_id=user.id, role=user.role))
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity="passenger",
        entity_id=passenger.id,
        actor_user_id=user.id,
        region_id=passenger.region_id,
        after=passenger.model_dump(),
        redact=("nickname",),
    )
    await db.commit()
    return masked(passenger)
