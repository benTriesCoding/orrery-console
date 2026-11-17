"""Live state and WebSocket messages (requirements 5.2, 7.3)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UtcDatetime
from app.schemas.enums import LiveStatus
from app.schemas.fleet import Vehicle
from app.schemas.operations import Call, Event
from app.schemas.stats import KpiSet


class VehicleLiveState(BaseModel):
    """Where a vehicle is right now and what it is doing."""

    vehicle_id: str
    region_id: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    heading_deg: float = Field(ge=0, lt=360)
    speed_mps: float = Field(ge=0)
    status: LiveStatus
    onboard_count: int = Field(ge=0)
    assigned_waiting_count: int = Field(ge=0)
    next_stop_id: str | None = None
    # Beyond requirements 5.2, needed by the dashboard (FR-DASH-02, FR-DASH-04):
    driver_id: str | None = None
    planned_stop_ids: list[str] = Field(
        default_factory=list, description="Upcoming stops in order (Routes layer)"
    )
    updated_at: UtcDatetime


class VehicleRoutePath(BaseModel):
    """The way a vehicle will drive from where it is now through its planned stops
    (FR-DASH-02 Routes layer, D-191): along the roads where the region has them."""

    vehicle_id: str
    planned_stop_ids: list[str] = Field(description="The planned stops the path was made for")
    path: str = Field(description="Encoded polyline (precision 5), from the vehicle's position")


class LiveDriver(BaseModel):
    """The driver of a vehicle on the map (FR-DASH-04 popover). Name only, no contact data."""

    id: str
    name: str


class LiveSnapshot(BaseModel):
    """Full live state of one region (GET /live/snapshot and the first WebSocket message)."""

    region_id: str
    ts: UtcDatetime
    vehicles: list[Vehicle] = Field(description="Active vehicles (FR-FLEET-04)")
    live_states: list[VehicleLiveState]
    drivers: list[LiveDriver] = Field(description="Drivers of the vehicles in live_states")
    active_calls: list[Call] = Field(description="Calls not yet completed or cancelled")
    recent_events: list[Event] = Field(description="Latest events, newest first (max 50)")


class _Message(BaseModel):
    """A WebSocket message {"type", "ts", "data"}; type is required in the generated types."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class SnapshotMessage(_Message):
    type: Literal["snapshot"] = "snapshot"
    ts: UtcDatetime
    data: LiveSnapshot


class PositionsMessage(_Message):
    type: Literal["positions"] = "positions"
    ts: UtcDatetime
    data: list[VehicleLiveState]


class EventMessage(_Message):
    type: Literal["event"] = "event"
    ts: UtcDatetime
    data: Event


class CallUpdateMessage(_Message):
    type: Literal["call_update"] = "call_update"
    ts: UtcDatetime
    data: Call


class KpiTickMessage(_Message):
    type: Literal["kpi_tick"] = "kpi_tick"
    ts: UtcDatetime
    data: KpiSet


class PingMessage(_Message):
    type: Literal["ping"] = "ping"
    ts: UtcDatetime
    data: dict[str, str] = Field(default_factory=dict)


LiveMessage = Annotated[
    SnapshotMessage
    | PositionsMessage
    | EventMessage
    | CallUpdateMessage
    | KpiTickMessage
    | PingMessage,
    Field(discriminator="type"),
]
