"""Building blocks shared by every schema (requirements 5.1).

- UtcDatetime: timestamps are timezone-aware and always converted to UTC.
- LocalizedText: {"ko": "...", "en": "..."}; any locale code can be added later.
- ServiceTime: local wall-clock "HH:MM" from 00:00 to 29:59, so a service day
  can run past midnight (e.g. "25:00" = 01:00 next day), as in GTFS.
- Record / RegionScoped: the id, region_id, created_at, updated_at and
  external_ref fields every entity carries.
"""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.schemas.enums import FleetType

# ---------------------------------------------------------------- scalar types


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _check_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("unknown IANA timezone") from exc
    return value


def _check_regex(value: str) -> str:
    try:
        re.compile(value)
    except re.error as exc:
        raise ValueError("invalid regular expression") from exc
    return value


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
"""Timezone-aware datetime, stored and sent in UTC (ISO 8601 with "Z")."""

LocaleCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
"""BCP 47 language tag such as "en", "ko" or "en-US"."""

LocalizedText = Annotated[
    dict[LocaleCode, Annotated[str, StringConstraints(min_length=1, max_length=200)]],
    Field(min_length=1, examples=[{"ko": "과학단지 북문", "en": "Science Park North"}]),
]

TimezoneName = Annotated[str, AfterValidator(_check_timezone), Field(examples=["Asia/Seoul"])]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]  # ISO 3166-1 alpha-2
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]  # ISO 4217
RegexPattern = Annotated[str, StringConstraints(max_length=200), AfterValidator(_check_regex)]

ServiceTime = Annotated[
    str,
    StringConstraints(pattern=r"^([01]\d|2\d):[0-5]\d$"),
    Field(description="Local wall-clock time HH:MM, 00:00-29:59", examples=["06:00", "25:00"]),
]

Phone = Annotated[str, StringConstraints(pattern=r"^[0-9+\-() ]{3,32}$")]
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=100)]
LongText = Annotated[str, StringConstraints(max_length=10_000)]

Weekday = Annotated[int, Field(ge=0, le=6, description="0 = Monday ... 6 = Sunday")]
Metres = Annotated[int, Field(ge=0, description="Distance in metres")]
Seconds = Annotated[int, Field(ge=0, description="Duration in seconds")]


# ---------------------------------------------------------------- geometry


class LatLng(BaseModel):
    """WGS 84 point."""

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


Position = tuple[float, float]
"""GeoJSON position: [longitude, latitude] (note the order)."""


class GeoPolygon(BaseModel):
    type: Literal["Polygon"]
    coordinates: list[list[Position]]


class GeoMultiPolygon(BaseModel):
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[Position]]]


AreaGeometry = Annotated[GeoPolygon | GeoMultiPolygon, Field(discriminator="type")]


# ---------------------------------------------------------------- base models


class InputModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, text is trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Record(BaseModel):
    """Fields every stored record has (requirements 5.1).

    from_attributes lets us build it from a DB row.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(description="Opaque ID; clients never parse it")
    created_at: UtcDatetime
    updated_at: UtcDatetime
    external_ref: str | None = Field(default=None, description="The provider's native ID")


class RegionScoped(Record):
    """A record that belongs to exactly one region."""

    region_id: str


class FleetTyped(BaseModel):
    """Adds fleet_type (R-6) so other fleet types fit without schema rewrites."""

    fleet_type: FleetType = FleetType.DRT
