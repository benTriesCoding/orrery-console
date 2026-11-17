"""The simulator's own copies of the API's enumeration values (requirements 5.3).

The simulator may not import the backend (D-005), so the values it produces are
defined here as plain string enums. They must stay identical to app/schemas/enums.py;
a backend test compares the two, so a rename in one place cannot go unnoticed.
"""

from enum import StrEnum


class StopCallType(StrEnum):
    ON_DEMAND = "on_demand"
    RESERVATION = "reservation"
    BOTH = "both"


class BookingType(StrEnum):
    ON_DEMAND = "on_demand"
    RESERVATION = "reservation"


class CallChannel(StrEnum):
    APP = "app"
    PHONE = "phone"
    STAFF = "staff"


class CallStatus(StrEnum):
    REQUESTED = "requested"
    ASSIGNED = "assigned"
    WAITING_PICKUP = "waiting_pickup"
    ON_BOARD = "on_board"
    COMPLETED = "completed"
    CANCELLED_RIDER = "cancelled_rider"
    CANCELLED_SYSTEM = "cancelled_system"
    NO_SHOW = "no_show"


class EventType(StrEnum):
    CALL_CREATED = "call_created"
    DISPATCH_ASSIGNED = "dispatch_assigned"
    VEHICLE_ARRIVED = "vehicle_arrived"
    PASSENGER_BOARDED = "passenger_boarded"
    PASSENGER_ALIGHTED = "passenger_alighted"
    VEHICLE_DEPARTED = "vehicle_departed"
    CALL_CANCELLED = "call_cancelled"
    NO_SHOW = "no_show"
    VEHICLE_STATUS_CHANGED = "vehicle_status_changed"


class LiveStatus(StrEnum):
    OFFLINE = "offline"
    IDLE = "idle"
    IN_SERVICE = "in_service"
    ON_BREAK = "on_break"
    RETURNING = "returning"


class BlockKind(StrEnum):
    PREP_WRAPUP = "prep_wrapup"
    IN_SERVICE = "in_service"
    BREAK = "break"
    RESERVED_SERVICE = "reserved_service"
    ROUTE_RESERVATION = "route_reservation"
    FIXED_ROUTE = "fixed_route"


class InquiryType(StrEnum):
    PAYMENT = "payment"
    USAGE = "usage"
    LOST_ITEM = "lost_item"
    DRIVER = "driver"
    OTHER = "other"


class Outcome(StrEnum):
    """What will happen to a call, decided when it is created (FR-SIM-06)."""

    SERVED = "served"
    RIDER_CANCELS = "rider_cancels"
    SYSTEM_REJECTS = "system_rejects"
    NO_SHOW = "no_show"
