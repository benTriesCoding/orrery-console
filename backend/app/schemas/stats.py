"""KPI set (requirements 6.3) and the Statistics charts (FR-STAT-04).

Both are computed by the provider, so a dispatch system's own definitions can be used later.
"""

from datetime import date

from pydantic import BaseModel, Field

from app.schemas.common import Metres, UtcDatetime
from app.schemas.enums import CallOutcome


class KpiSet(BaseModel):
    """KPIs for one region over [period_start, period_end). null = no data to compute it."""

    region_id: str
    period_start: UtcDatetime
    period_end: UtcDatetime
    calls: int = Field(ge=0, description="Calls created in the period")
    completed_trips: int = Field(ge=0, description="Calls with status completed")
    riders_served: int = Field(ge=0, description="Sum of party_size over completed calls")
    cancellations: int = Field(ge=0, description="Calls cancelled by rider or system")
    no_shows: int = Field(ge=0)
    distance_m: Metres = Field(description="Sum of distance over trips")
    avg_wait_s: float | None = Field(default=None, ge=0)
    avg_expected_wait_cancelled_s: float | None = Field(default=None, ge=0)
    detour_rate_distance_pct: float | None = None
    detour_rate_time_pct: float | None = None
    occupancy: float | None = Field(
        default=None, ge=0, description="Rider-hours / in-service vehicle-hours"
    )
    pooling_ratio: float | None = Field(
        default=None, ge=0, le=1, description="Share of completed calls that shared the vehicle"
    )


class OutcomeCount(BaseModel):
    outcome: CallOutcome
    calls: int = Field(ge=0)


class HourCount(BaseModel):
    hour: int = Field(ge=0, le=23, description="Hour of the day in the region's time zone")
    calls: int = Field(ge=0)


class DayCount(BaseModel):
    day: date = Field(description="A day in the region's calendar")
    calls: int = Field(ge=0, description="Calls created that day")
    completed: int = Field(ge=0, description="Of those, calls with status completed")


class StatsCharts(BaseModel):
    """The Statistics charts for one region over [period_start, period_end) (FR-STAT-04).

    Counted over the calls created in the period, like the KPIs: every outcome in a fixed
    order (zeros included), pooled and solo completed calls, all 24 hours and every day of
    the period (zeros included).
    """

    region_id: str
    period_start: UtcDatetime
    period_end: UtcDatetime
    outcomes: list[OutcomeCount]
    pooled: int = Field(ge=0, description="Completed calls that shared the vehicle")
    solo: int = Field(ge=0, description="Completed calls that rode alone")
    by_hour: list[HourCount] = Field(description="24 entries, hour 0 to 23")
    daily: list[DayCount]
