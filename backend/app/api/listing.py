"""Shared list parameters for every list endpoint (requirements 7.1, R-5).

    page       1-based (default 1)
    page_size  10, 20, 50 or 100 (default 20)
    sort       field:asc or field:desc, several separated by commas; fields whitelisted
    q          free search text (at most 100 characters)
    q_field    which whitelisted field q searches; "all" (default) searches every one
    date_from  first day of a period, YYYY-MM-DD in the region's own calendar
    date_to    last day of the period (included); both dates or neither, at most 366 days

Each endpoint declares its own whitelists and adds its own typed filters:

    @router.get("/trips")
    async def list_trips(
        vehicle_id: str | None = None,
        query: Query = Depends(list_params(sort_fields=("started_at",), q_fields=("stop",))),
        dates: DateRange = Depends(date_range_params),
        region: Region = Depends(current_region),
    ) -> Page[Trip]:
        query = with_period(with_filters(query, vehicle_id=vehicle_id), dates, region)

The region-local dates become a UTC [start, end) range here (D-018), so providers never
do timezone maths. Bad values give a 422 problem with one field error
(codes: enum, invalid_sort, missing, invalid_range).
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from http import HTTPStatus

from fastapi import Depends
from fastapi import Query as Param

from app.api.deps import get_region_scope
from app.core.errors import AppError
from app.core.periods import date_range
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.enums import SortDirection
from app.schemas.problem import FieldError
from app.schemas.query import PAGE_SIZES, FilterValue, Query, RegionScope, SortSpec
from app.schemas.region import Region

Q_FIELD_ALL = "all"


class ListParamError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"

    @classmethod
    def for_field(
        cls, field: str, message: str, code: str, **params: str | int | float | bool
    ) -> "ListParamError":
        error = FieldError(field=field, message=message, code=code, params=params or None)
        return cls(errors=[error])


def parse_sort(value: str | None, allowed: Sequence[str]) -> list[SortSpec]:
    """Parse e.g. code:asc,status:desc into SortSpecs (ListParamError if not allowed)."""
    if not value:
        return []
    specs = []
    for part in value.split(","):
        field, _, direction = part.strip().partition(":")
        if field not in allowed or direction not in (SortDirection.ASC, SortDirection.DESC):
            raise ListParamError.for_field(
                "sort",
                f"Use field:asc or field:desc with a field from: {', '.join(allowed)}",
                "invalid_sort",
                allowed=", ".join(allowed),
            )
        specs.append(SortSpec(field=field, direction=SortDirection(direction)))
    return specs


def list_params(
    *, sort_fields: Sequence[str], q_fields: Sequence[str]
) -> Callable[..., Awaitable[Query]]:
    """A dependency that reads and checks the shared list parameters into a Query."""
    q_choices = (Q_FIELD_ALL, *q_fields)

    async def read(
        page: int = Param(default=1, ge=1, description="Page number, from 1"),
        page_size: int = Param(
            default=20,
            description="Rows per page",
            json_schema_extra={"enum": list(PAGE_SIZES)},
        ),
        sort: str | None = Param(
            default=None, description=f"field:asc or field:desc; fields: {', '.join(sort_fields)}"
        ),
        q: str | None = Param(default=None, max_length=100, description="Search text"),
        q_field: str | None = Param(
            default=None, description=f"Field q searches: {', '.join(q_choices)} (default all)"
        ),
    ) -> Query:
        if page_size not in PAGE_SIZES:
            raise ListParamError.for_field(
                "page_size",
                "Use 10, 20, 50 or 100",
                "enum",
                allowed=", ".join(str(size) for size in PAGE_SIZES),
            )
        if q_field is not None and q_field not in q_choices:
            choices = ", ".join(q_choices)
            raise ListParamError.for_field(
                "q_field", f"Use one of: {choices}", "enum", allowed=choices
            )
        text = q.strip() if q else None
        return Query(
            page=page,
            page_size=page_size,
            sort=parse_sort(sort, sort_fields),
            q=text or None,
            q_field=None if q_field == Q_FIELD_ALL else q_field,
        )

    return read


# ---------------------------------------------------------------- typed filters


def with_filters(query: Query, **filters: object) -> Query:
    """The query with these filters added; None and empty values are left out.

    Enum members become their string values, so providers only ever see plain values.
    """
    chosen: dict[str, FilterValue] = {}
    for name, value in filters.items():
        if value is None or value == "" or value == []:
            continue
        if isinstance(value, Enum):
            chosen[name] = str(value.value)
        elif isinstance(value, list | tuple):
            chosen[name] = [str(item.value if isinstance(item, Enum) else item) for item in value]
        elif isinstance(value, str | int | bool):
            chosen[name] = value
        else:
            raise TypeError(f"unsupported filter value for {name}: {type(value).__name__}")
    return query.model_copy(update={"filters": {**query.filters, **chosen}})


# ---------------------------------------------------------------- region-local date ranges


@dataclass(frozen=True)
class DateRange:
    """date_from..date_to in the region's calendar (both included), or no range at all."""

    date_from: date | None = None
    date_to: date | None = None


async def date_range_params(
    date_from: date | None = Param(default=None, description="First day, YYYY-MM-DD (region)"),
    date_to: date | None = Param(default=None, description="Last day (included), YYYY-MM-DD"),
) -> DateRange:
    """Both dates or neither; date_to not before date_from; at most 366 days."""
    if date_from is None and date_to is None:
        return DateRange()
    if date_from is None or date_to is None:
        missing = "date_from" if date_from is None else "date_to"
        raise ListParamError.for_field(missing, "Both dates are required", "missing")
    try:
        date_range(date_from, date_to, "UTC")  # the same checks the conversion makes later
    except ValueError as exc:
        raise ListParamError.for_field("date_to", str(exc), "invalid_range") from exc
    return DateRange(date_from, date_to)


async def current_region(
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Region:
    """The region the request works in, with its timezone and settings (404 if unknown)."""
    regions = await provider.list_regions(scope)
    if not regions:
        raise NotFoundError("region", scope.target_region_id)
    return regions[0]


def with_period(query: Query, dates: DateRange, region: Region) -> Query:
    """The query limited to the dates, as a UTC [start, end) range (unchanged without dates)."""
    if dates.date_from is None or dates.date_to is None:
        return query
    start, end = date_range(dates.date_from, dates.date_to, region.timezone)
    return query.model_copy(update={"period_start": start, "period_end": end})
