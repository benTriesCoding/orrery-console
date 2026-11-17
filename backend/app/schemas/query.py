"""Types every provider method uses: RegionScope, Actor, Query and Page[T] (requirements 6.1)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UtcDatetime
from app.schemas.enums import Role, SortDirection

PAGE_SIZES = (10, 20, 50, 100)

FilterValue = str | int | bool | list[str]


class RegionScope(BaseModel):
    """What a provider call may see (P-1). Built by the API from the logged-in user.

    region_ids: regions the call may read or write (usually just the requested one).
    operator_id: set for operator accounts; limits fleet data to that operator.
    all_regions: admin listing every region (only list_regions uses it).
    """

    model_config = ConfigDict(frozen=True)

    region_ids: frozenset[str]
    operator_id: str | None = None
    all_regions: bool = False

    def allows_region(self, region_id: str) -> bool:
        return self.all_regions or region_id in self.region_ids

    def allows_operator(self, operator_id: str) -> bool:
        return self.operator_id is None or self.operator_id == operator_id

    @property
    def target_region_id(self) -> str:
        """The single region a write goes to. Writes need exactly one region in scope."""
        if len(self.region_ids) != 1:
            raise ValueError("a write needs exactly one region in scope")
        return next(iter(self.region_ids))


class Actor(BaseModel):
    """Who performs a write; recorded on calls and in the audit log."""

    model_config = ConfigDict(frozen=True)

    user_id: str
    role: Role


class SortSpec(BaseModel):
    field: str
    direction: SortDirection = SortDirection.ASC


class Query(BaseModel):
    """List parameters (P-2, requirements 7.1).

    The API whitelists filters and sort fields per endpoint.
    period_start / period_end are UTC instants; the API converts the region-local
    date_from / date_to it receives. The range is half-open: start <= t < end.
    """

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, json_schema_extra={"enum": list(PAGE_SIZES)})
    sort: list[SortSpec] = Field(default_factory=list)
    q: str | None = Field(default=None, max_length=100)
    q_field: str | None = None
    period_start: UtcDatetime | None = None
    period_end: UtcDatetime | None = None
    filters: dict[str, FilterValue] = Field(default_factory=dict)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    def in_period(self, value: datetime) -> bool:
        if self.period_start is not None and value < self.period_start:
            return False
        return not (self.period_end is not None and value >= self.period_end)


class Page[T](BaseModel):
    """One page of a list (P-2): {items, total, page, page_size}."""

    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
