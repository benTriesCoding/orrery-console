"""What the simulator reports: calls, trips, events and vehicle states, and the sink they go to.

The engine never stores or sends anything itself (D-005). It hands every change to a
Sink, in the order the changes happen:
- call_changed: a call was created or its status (or anything else) changed;
- trip_finished: a vehicle finished driving from one stop to the next (one Trip, requirements 1.4);
- event: something happened that the event log shows (requirements 5.3 event types);
- inquiry: a rider sent a question through the app (FR-CS-04).

All records are read-only snapshots, so a sink may keep them without copying.
Field names match the API schemas (app/schemas/operations.py, live.py), so MockProvider
can map them one to one. Event params hold codes and numbers only, never finished
sentences: the UI builds the message in the user's language (NFR-I18N-08).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from simulator.geo import LatLng
from simulator.kinds import (
    BookingType,
    CallChannel,
    CallStatus,
    EventType,
    InquiryType,
    LiveStatus,
)

EventParam = str | int | float | bool | None


@dataclass(frozen=True)
class CallRecord:
    id: str
    passenger_id: str
    booking_type: BookingType
    channel: CallChannel
    requested_at: datetime
    reserved_for: datetime | None
    pickup_stop_id: str
    dropoff_stop_id: str
    party_size: int
    status: CallStatus
    vehicle_id: str | None = None
    est_wait_s: int | None = None
    picked_up_at: datetime | None = None
    dropped_off_at: datetime | None = None
    cancel_reason: str | None = None
    # The pickup window the rider was offered (D-194): set when an on-demand call is first
    # given a vehicle, or when a reservation is booked.
    pickup_window_from: datetime | None = None
    pickup_window_until: datetime | None = None


@dataclass(frozen=True)
class InquiryRecord:
    """A question a rider sent (title and body are the rider's own words, in their language)."""

    id: str
    passenger_id: str
    type: InquiryType
    title: str
    body: str
    created_at: datetime


@dataclass(frozen=True)
class TripRecord:
    id: str
    vehicle_id: str
    driver_id: str | None
    operator_id: str
    from_stop_id: str
    to_stop_id: str
    started_at: datetime
    ended_at: datetime
    distance_m: int
    call_ids: tuple[str, ...]  # calls on board during the drive
    path: str  # encoded polyline (precision 5)


@dataclass(frozen=True)
class EventRecord:
    id: str
    ts: datetime
    type: EventType
    vehicle_id: str | None = None
    stop_id: str | None = None
    call_id: str | None = None
    passenger_ids: tuple[str, ...] = ()  # public IDs, e.g. "DJ000123"
    params: Mapping[str, EventParam] = field(default_factory=dict)


@dataclass(frozen=True)
class VehicleState:
    vehicle_id: str
    position: LatLng
    heading_deg: float
    speed_mps: float
    status: LiveStatus
    onboard_count: int
    assigned_waiting_count: int
    next_stop_id: str | None
    driver_id: str | None
    planned_stop_ids: tuple[str, ...]
    updated_at: datetime


class Sink(Protocol):
    def call_changed(self, call: CallRecord) -> None: ...

    def trip_finished(self, trip: TripRecord) -> None: ...

    def event(self, event: EventRecord) -> None: ...

    def inquiry(self, inquiry: InquiryRecord) -> None: ...


@dataclass
class ListSink:
    """A sink that keeps everything in lists (tests and the standalone runner)."""

    calls: dict[str, CallRecord] = field(default_factory=dict)  # latest version of each call
    call_updates: list[CallRecord] = field(default_factory=list)
    trips: list[TripRecord] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)
    inquiries: list[InquiryRecord] = field(default_factory=list)

    def call_changed(self, call: CallRecord) -> None:
        self.calls[call.id] = call
        self.call_updates.append(call)

    def trip_finished(self, trip: TripRecord) -> None:
        self.trips.append(trip)

    def event(self, event: EventRecord) -> None:
        self.events.append(event)

    def inquiry(self, inquiry: InquiryRecord) -> None:
        self.inquiries.append(inquiry)
