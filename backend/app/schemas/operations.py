"""Operations: calls, trips, events, schedules, operating rules, trip replay (requirements 5.2)."""

from datetime import date
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import (
    FleetTyped,
    InputModel,
    Metres,
    RegionScoped,
    Seconds,
    ServiceTime,
    TimezoneName,
    UtcDatetime,
    Weekday,
)
from app.schemas.enums import (
    BookingType,
    CallChannel,
    CallStatus,
    EventType,
    ScheduleBlockKind,
    ScheduleStatus,
)

# ---------------------------------------------------------------- calls


class Call(FleetTyped, RegionScoped):
    passenger_id: str
    booking_type: BookingType
    channel: CallChannel
    requested_at: UtcDatetime
    reserved_for: UtcDatetime | None = None
    pickup_stop_id: str
    dropoff_stop_id: str
    party_size: int = Field(ge=1, le=10)
    status: CallStatus
    vehicle_id: str | None = None
    est_wait_s: Seconds | None = None
    picked_up_at: UtcDatetime | None = None
    dropped_off_at: UtcDatetime | None = None
    cancel_reason: str | None = Field(default=None, max_length=300)
    created_by_user_id: str | None = None
    pickup_window_from: UtcDatetime | None = Field(
        default=None,
        description="Start of the pickup window offered to the rider (D-194): on-demand "
        "calls once a vehicle is found, reservations when booked",
    )
    pickup_window_until: UtcDatetime | None = Field(
        default=None, description="End of the offered pickup window: the promised latest pickup"
    )
    # Read-only labels the provider fills in for lists (FR-CS-01, FR-PAX-03): the rider and
    # the vehicle as they are now. Live messages leave them empty.
    passenger_public_id: str | None = Field(default=None, description="e.g. DJ000123")
    passenger_nickname: str | None = None
    passenger_phone_last4: str | None = Field(default=None, description="Last 4 digits only")
    vehicle_name: str | None = Field(default=None, description="The vehicle's display name")
    vehicle_plate: str | None = None


class CallIn(InputModel):
    """A call registered by staff for a phone-in rider (FR-CS-02).

    The provider checks what needs the region's data and reports it per field: the rider
    (unknown_passenger, passenger_inactive), the stops (unknown_stop, same_stop, and
    stop_call_type when the pickup does not serve the booking type) and the reservation time
    (missing, reservation_only, reservation_too_soon, reservation_too_late).
    """

    passenger_id: str
    booking_type: BookingType
    channel: Literal[CallChannel.PHONE, CallChannel.STAFF] = CallChannel.PHONE
    pickup_stop_id: str
    dropoff_stop_id: str
    party_size: int = Field(default=1, ge=1, le=4)
    reserved_for: UtcDatetime | None = None


class CallEstimate(BaseModel):
    """What dispatch would do with an on-demand call made now (FR-CS-02), before confirming.

    available false: no vehicle could take it now; it would wait and be retried. For a
    reservation only the pickup window is given (a vehicle is chosen shortly before the time);
    a time without room is refused like a registration (reserved_for: reservation_full).
    The pickup window is what the rider would be offered (D-194).
    """

    available: bool
    est_wait_s: Seconds | None = None
    vehicle_id: str | None = None
    vehicle_name: str | None = None
    pickup_window_from: UtcDatetime | None = None
    pickup_window_until: UtcDatetime | None = None


class CancelReason(StrEnum):
    """Why staff cancel a call (FR-CS-03); "other" needs a note."""

    RIDER_REQUEST = "rider_request"
    DUPLICATE = "duplicate"
    ENTERED_BY_MISTAKE = "entered_by_mistake"
    OTHER = "other"


class CallCancelIn(InputModel):
    reason: CancelReason
    note: str | None = Field(default=None, max_length=200)


# ---------------------------------------------------------------- trips and events


class Trip(FleetTyped, RegionScoped):
    """One vehicle movement between two stops, carrying zero or more calls.

    The last four fields are read-only labels the provider fills in for lists and exports
    (FR-OPS-11): names as they are now, and the public IDs of the riders on board.
    """

    vehicle_id: str
    driver_id: str | None = None
    operator_id: str
    from_stop_id: str
    to_stop_id: str
    started_at: UtcDatetime
    ended_at: UtcDatetime
    distance_m: Metres
    call_ids: list[str] = Field(default_factory=list)
    path: str | None = Field(default=None, description="Encoded polyline (precision 5)")
    vehicle_name: str | None = Field(default=None, description="The vehicle's display name")
    operator_name: str | None = None
    driver_name: str | None = None
    passenger_ids: list[str] = Field(
        default_factory=list, description="Public IDs of the riders on board, e.g. DJ000123"
    )


EventParam = str | int | float | bool | None


class Event(RegionScoped):
    """Something that happened. The UI builds the message from type + params (NFR-I18N-08)."""

    ts: UtcDatetime
    type: EventType
    vehicle_id: str | None = None
    stop_id: str | None = None
    call_id: str | None = None
    passenger_ids: list[str] = Field(default_factory=list)
    params: dict[str, EventParam] = Field(default_factory=dict)


class TimedPoint(BaseModel):
    ts: UtcDatetime
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class TripReplay(BaseModel):
    """A vehicle's movements in a time window (FR-OPS-05..08)."""

    vehicle_id: str
    start: UtcDatetime
    end: UtcDatetime
    path: list[TimedPoint]
    trips: list[Trip]
    events: list[Event]
    driver_ids: list[str]
    distance_m: Metres


# ---------------------------------------------------------------- schedules


class ScheduleBlock(RegionScoped):
    """One block of a vehicle's week. Times are local wall-clock (NFR-I18N-09)."""

    schedule_id: str
    vehicle_id: str
    weekday: Weekday
    start_time: ServiceTime
    end_time: ServiceTime
    kind: ScheduleBlockKind

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if self.end_time <= self.start_time:  # "HH:MM" strings sort like times
            raise ValueError("end_time must be after start_time")
        return self


class ScheduleBlockIn(InputModel):
    """One block of a new schedule (FR-OPS-04); times are local wall-clock (NFR-I18N-09)."""

    vehicle_id: str
    weekday: Weekday
    start_time: ServiceTime
    end_time: ServiceTime
    kind: ScheduleBlockKind

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class ScheduleIn(FleetTyped, InputModel):
    """A new version of an operator's weekly timetable (FR-OPS-04), in effect from
    effective_from; the provider makes it the operator's schedule from that day on."""

    operator_id: str
    effective_from: date
    source_file_name: str | None = Field(default=None, max_length=200)
    blocks: list[ScheduleBlockIn] = Field(min_length=1, max_length=5000)


class ScheduleVersion(FleetTyped, RegionScoped):
    """One version of an operator's weekly timetable, valid from effective_from (no blocks)."""

    operator_id: str
    effective_from: date
    timezone: TimezoneName = Field(description="IANA timezone the block times refer to")
    source_file_name: str | None = None
    registered_at: UtcDatetime
    status: ScheduleStatus


class Schedule(ScheduleVersion):
    """A weekly timetable for one operator, valid from effective_from, with its blocks."""

    blocks: list[ScheduleBlock] = Field(default_factory=list)


# ---------------------------------------------------------------- operating rules


class OperatingRules(FleetTyped, RegionScoped):
    """One operator's operating rules as the provider stores them (FR-OPS-15).

    updated_by is the console user who saved them last (None: never changed in the console).
    """

    operator_id: str
    max_wait_s: Seconds
    max_detour_pct: int = Field(ge=0, le=500)
    arrival_notice_s: Seconds
    arrival_notice_m: Metres
    updated_by: str | None = None


class OperatingRulesIn(InputModel):
    """The rules an administrator sets for an operator, within these ranges (FR-OPS-15)."""

    max_wait_s: int = Field(ge=300, le=7200, description="Longest wait for a vehicle (5-120 min)")
    max_detour_pct: int = Field(ge=0, le=200, description="Longest detour, % of the direct ride")
    arrival_notice_s: int = Field(
        ge=0, le=1800, description="Tell the rider this long before the vehicle arrives (0-30 min)"
    )
    arrival_notice_m: int = Field(
        ge=0, le=5000, description="...or when it is this close to the pickup (0-5,000 m)"
    )


# requirements 9.1: what applies to an operator whose rules were never set.
DEFAULT_OPERATING_RULES = OperatingRulesIn(
    max_wait_s=3600, max_detour_pct=50, arrival_notice_s=180, arrival_notice_m=500
)


class OperatorRules(BaseModel):
    """One row of the Operating rules page: an operator and the rules that apply to it."""

    operator_id: str
    operator_name: str
    is_default: bool = Field(description="No rules stored yet: the requirements 9.1 defaults apply")
    max_wait_s: Seconds
    max_detour_pct: int
    arrival_notice_s: Seconds
    arrival_notice_m: Metres
    updated_at: UtcDatetime | None = None
    updated_by: str | None = Field(default=None, description="Console user who saved them last")
    updated_by_name: str | None = Field(default=None, description="That user's display name")
