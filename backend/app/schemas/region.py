"""Region: one deployment (a city or district) with its own settings (requirements 5.2, 11)."""

from pydantic import Field

from app.schemas.common import (
    CountryCode,
    CurrencyCode,
    LatLng,
    LocaleCode,
    LocalizedText,
    Record,
    RegexPattern,
    TimezoneName,
    Weekday,
)
from app.schemas.enums import DistanceUnit


class Region(Record):
    """A region is the top of the scope tree, so it has no region_id of its own."""

    code: str = Field(pattern=r"^[A-Z0-9]{2,8}$", examples=["DJ"])
    name: LocalizedText
    country_code: CountryCode
    timezone: TimezoneName
    default_locale: LocaleCode
    currency: CurrencyCode
    distance_unit: DistanceUnit
    phone_country_code: str = Field(pattern=r"^\+\d{1,3}$", examples=["+82"])
    minor_age_threshold: int = Field(ge=0, le=25)
    map_center: LatLng
    map_zoom: int = Field(ge=1, le=20)
    is_active: bool = True
    # Per-region settings beyond requirements 5.2 (NFR-I18N-07, FR-FLEET-03):
    plate_pattern: RegexPattern | None = Field(
        default=None, description="Regex a plate number must match; null = free text"
    )
    first_day_of_week: Weekday = 0
