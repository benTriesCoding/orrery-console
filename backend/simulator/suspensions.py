"""Service suspensions (FR-ADM-02): planned pauses of service the simulation respects.

A suspension stops service for one booking type or both, either in the whole region or at
some service areas, stops or vehicles, from date_from to date_to (local service days, both
included), on some weekdays (none listed = every day) and within a local time window on
those days (none = the whole day). Window times are minutes after the service day's
midnight and, like schedule blocks, may run past midnight ("25:00" is 01:00 the next
morning, still part of the earlier service day).

While a suspension is in effect:
- no new call starts or ends at a suspended stop (or a stop in a suspended service area);
  riders cannot book one, so the demand model's call is simply not made;
- a suspended vehicle takes no new calls of that booking type;
- in the whole region: both at once.
Calls already made keep going. For a reservation, what counts is its pickup time.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from simulator.kinds import BookingType

_LONGEST_WINDOW_DAYS = 2  # a window may end at 29:59, so look back one service day


@dataclass(frozen=True)
class SimSuspension:
    id: str
    title: str
    booking_types: frozenset[BookingType]
    date_from: date
    date_to: date
    whole_region: bool = False
    area_ids: frozenset[str] = frozenset()
    stop_ids: frozenset[str] = frozenset()
    vehicle_ids: frozenset[str] = frozenset()
    weekdays: frozenset[int] = frozenset()  # 0 = Monday; empty = every day
    start_min: int | None = None  # both None = all day
    end_min: int | None = None

    def covers(self, local: datetime) -> bool:
        """Is the suspension in effect at this local wall-clock moment?"""
        today = local.date()
        for back in range(_LONGEST_WINDOW_DAYS):
            day = today - timedelta(days=back)
            if not self.date_from <= day <= self.date_to:
                continue
            if self.weekdays and day.weekday() not in self.weekdays:
                continue
            minutes = (local.replace(tzinfo=None) - datetime(day.year, day.month, day.day)) / (
                timedelta(minutes=1)
            )
            if self.start_min is None or self.end_min is None:
                if back == 0:  # all day: the service day itself
                    return True
                continue
            if self.start_min <= minutes < self.end_min:
                return True
        return False

    def applies_to(self, booking_type: BookingType) -> bool:
        return booking_type in self.booking_types

    def stops_at(self, stop_id: str, area_id: str | None) -> bool:
        """Does it suspend this stop (directly, through its area or the whole region)?"""
        return (
            self.whole_region
            or stop_id in self.stop_ids
            or (area_id is not None and area_id in self.area_ids)
        )

    def stops_vehicle(self, vehicle_id: str) -> bool:
        return self.whole_region or vehicle_id in self.vehicle_ids


@dataclass(frozen=True)
class Suspensions:
    """A region's suspensions, asked about local moments in the region's timezone."""

    items: tuple[SimSuspension, ...]
    timezone: str
    _zone: ZoneInfo = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_zone", ZoneInfo(self.timezone))

    def in_effect(self, at: datetime) -> list[SimSuspension]:
        """The suspensions in effect at the instant `at` (timezone-aware)."""
        local = at.astimezone(self._zone)
        return [item for item in self.items if item.covers(local)]

    def stop_suspension(
        self,
        stop_id: str,
        area_id: str | None,
        booking_type: BookingType,
        at: datetime,
    ) -> SimSuspension | None:
        """The first suspension that closes this stop for this booking type at `at`."""
        for item in self.in_effect(at):
            if item.applies_to(booking_type) and item.stops_at(stop_id, area_id):
                return item
        return None

    def vehicle_suspended(self, vehicle_id: str, booking_type: BookingType, at: datetime) -> bool:
        return any(
            item.applies_to(booking_type) and item.stops_vehicle(vehicle_id)
            for item in self.in_effect(at)
        )


def booking_types_for(inactive_type: str) -> frozenset[BookingType]:
    """ "all_service" -> both booking types; "on_demand" or "reservation" -> that one."""
    if inactive_type == "all_service":
        return frozenset(BookingType)
    return frozenset({BookingType(inactive_type)})
