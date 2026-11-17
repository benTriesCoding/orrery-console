"""Translate between simulator records, MockProvider rows and API schemas.

- *_values(): a simulator record as column values for an INSERT/UPDATE of its table;
- *_schema(): a simulator record as the canonical API schema (R-2), for live messages;
- row_*(): a stored row as the API schema, where the shapes differ.

Enum values are the same strings everywhere (a test checks simulator/kinds.py against
app/schemas/enums.py), so values pass through unchanged.
"""

from datetime import datetime
from typing import Any

from app.providers.mock.models import CallRow, EventRow, TripRow
from app.schemas.live import VehicleLiveState
from app.schemas.operations import Call, Event, Trip
from simulator.records import CallRecord, EventRecord, InquiryRecord, TripRecord, VehicleState


def call_values(call: CallRecord, region_id: str, now: datetime) -> dict[str, Any]:
    return {
        "id": call.id,
        "region_id": region_id,
        "created_at": call.requested_at,
        "updated_at": now,
        "passenger_id": call.passenger_id,
        "booking_type": call.booking_type.value,
        "channel": call.channel.value,
        "requested_at": call.requested_at,
        "reserved_for": call.reserved_for,
        "pickup_stop_id": call.pickup_stop_id,
        "dropoff_stop_id": call.dropoff_stop_id,
        "party_size": call.party_size,
        "status": call.status.value,
        "vehicle_id": call.vehicle_id,
        "est_wait_s": call.est_wait_s,
        "picked_up_at": call.picked_up_at,
        "dropped_off_at": call.dropped_off_at,
        "cancel_reason": call.cancel_reason,
        "pickup_window_from": call.pickup_window_from,
        "pickup_window_until": call.pickup_window_until,
    }


def inquiry_values(inquiry: InquiryRecord, region_id: str) -> dict[str, Any]:
    return {
        "id": inquiry.id,
        "region_id": region_id,
        "created_at": inquiry.created_at,
        "updated_at": inquiry.created_at,
        "passenger_id": inquiry.passenger_id,
        "type": inquiry.type.value,
        "title": inquiry.title,
        "body": inquiry.body,
        "status": "pending",
    }


def trip_values(trip: TripRecord, region_id: str) -> dict[str, Any]:
    return {
        "id": trip.id,
        "region_id": region_id,
        "created_at": trip.ended_at,
        "updated_at": trip.ended_at,
        "vehicle_id": trip.vehicle_id,
        "driver_id": trip.driver_id,
        "operator_id": trip.operator_id,
        "from_stop_id": trip.from_stop_id,
        "to_stop_id": trip.to_stop_id,
        "started_at": trip.started_at,
        "ended_at": trip.ended_at,
        "distance_m": trip.distance_m,
        "path": trip.path,
    }


def event_values(event: EventRecord, region_id: str) -> dict[str, Any]:
    return {
        "id": event.id,
        "region_id": region_id,
        "created_at": event.ts,
        "updated_at": event.ts,
        "ts": event.ts,
        "type": event.type.value,
        "vehicle_id": event.vehicle_id,
        "stop_id": event.stop_id,
        "call_id": event.call_id,
        "passenger_ids": list(event.passenger_ids),
        "params": dict(event.params),
    }


def state_values(state: VehicleState, region_id: str) -> dict[str, Any]:
    return {
        "vehicle_id": state.vehicle_id,
        "region_id": region_id,
        "lat": state.position.lat,
        "lng": state.position.lng,
        "heading_deg": state.heading_deg,
        "speed_mps": state.speed_mps,
        "status": state.status.value,
        "onboard_count": state.onboard_count,
        "assigned_waiting_count": state.assigned_waiting_count,
        "next_stop_id": state.next_stop_id,
        "driver_id": state.driver_id,
        "planned_stop_ids": list(state.planned_stop_ids),
        "updated_at": state.updated_at,
    }


def call_schema(call: CallRecord, region_id: str, now: datetime) -> Call:
    return Call.model_validate(call_values(call, region_id, now))


def event_schema(event: EventRecord, region_id: str) -> Event:
    return Event.model_validate(event_values(event, region_id))


def state_schema(state: VehicleState, region_id: str) -> VehicleLiveState:
    return VehicleLiveState.model_validate(state_values(state, region_id))


def row_call(row: CallRow) -> Call:
    return Call.model_validate(row)


def row_event(row: EventRow) -> Event:
    return Event.model_validate(row)


TRIP_LABELS = ("call_ids", "vehicle_name", "operator_name", "driver_name", "passenger_ids")


def row_trip(row: TripRow, call_ids: list[str], **labels: Any) -> Trip:
    """A stored trip plus what is not in its row: the calls on board and display labels."""
    columns = {name: getattr(row, name) for name in Trip.model_fields if name not in TRIP_LABELS}
    return Trip.model_validate({**columns, "call_ids": call_ids, **labels})
