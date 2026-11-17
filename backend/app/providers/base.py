"""The provider contract: the only seam between the console and a dispatch system (requirements 6).

Rules (requirements 6.1):
- P-1 Every method is async, takes a RegionScope, and returns canonical schemas.
- P-2 List methods take a Query and return Page[T].
- P-3 Writes return the stored entity; errors are ProviderValidationError,
  NotFoundError or NotSupportedError (app/providers/errors.py).
- P-4 capabilities() tells the UI which actions the connected system supports.
- P-5 Every provider must pass the same contract tests (tests/contract/).

Routers and the UI never talk to a dispatch system except through this
interface (C-5), and only providers/factory.py decides which provider runs (R-1).
"""

from collections.abc import AsyncIterator, Sequence
from datetime import date, datetime
from typing import Protocol

from app.schemas.admin import ServiceSuspension, SuspensionIn
from app.schemas.content import ContentItem
from app.schemas.enums import ContentKind, VehicleStatus
from app.schemas.fleet import Driver, DriverIn, Operator, OperatorIn, Vehicle, VehicleIn
from app.schemas.live import LiveMessage, LiveSnapshot, VehicleRoutePath
from app.schemas.network import ServiceArea, ServiceAreaIn, Stop, StopIn
from app.schemas.operations import (
    Call,
    CallEstimate,
    CallIn,
    OperatingRules,
    OperatingRulesIn,
    Schedule,
    ScheduleIn,
    ScheduleVersion,
    Trip,
    TripReplay,
)
from app.schemas.provider import ProviderCapabilities, ProviderHealth
from app.schemas.query import Actor, Page, Query, RegionScope
from app.schemas.region import Region
from app.schemas.riders import Inquiry, Passenger, PassengerIn
from app.schemas.stats import KpiSet, StatsCharts


class DispatchProvider(Protocol):
    name: str
    """Short name shown in health reports, e.g. "mock"."""

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Called once at app startup (MockProvider starts its simulator here)."""
        ...

    async def close(self) -> None:
        """Called once at app shutdown."""
        ...

    # ------------------------------------------------------------ meta
    async def capabilities(self) -> ProviderCapabilities: ...

    async def health(self) -> ProviderHealth: ...

    # ------------------------------------------------------------ regions and reference data
    async def list_regions(self, scope: RegionScope) -> list[Region]: ...

    async def list_operators(self, scope: RegionScope, q: Query) -> Page[Operator]: ...

    async def get_operator(self, scope: RegionScope, id: str) -> Operator: ...

    async def upsert_operator(
        self, scope: RegionScope, data: OperatorIn, id: str | None = None
    ) -> Operator: ...

    # ------------------------------------------------------------ fleet
    async def list_vehicles(self, scope: RegionScope, q: Query) -> Page[Vehicle]: ...

    async def get_vehicle(self, scope: RegionScope, id: str) -> Vehicle: ...

    async def upsert_vehicle(
        self, scope: RegionScope, data: VehicleIn, id: str | None = None
    ) -> Vehicle: ...

    async def set_vehicle_status(
        self, scope: RegionScope, id: str, status: VehicleStatus
    ) -> Vehicle: ...

    async def list_drivers(self, scope: RegionScope, q: Query) -> Page[Driver]: ...

    async def get_driver(self, scope: RegionScope, id: str) -> Driver: ...

    async def upsert_driver(
        self, scope: RegionScope, data: DriverIn, id: str | None = None
    ) -> Driver: ...

    # ------------------------------------------------------------ network
    async def list_stops(self, scope: RegionScope, q: Query) -> Page[Stop]: ...

    async def get_stop(self, scope: RegionScope, id: str) -> Stop: ...

    async def upsert_stop(
        self, scope: RegionScope, data: StopIn, id: str | None = None
    ) -> Stop: ...

    async def list_service_areas(self, scope: RegionScope, q: Query) -> Page[ServiceArea]:
        """Filter kind; q searches the name (every language) and the description; sort kind,
        created_at. Default order: kind, then registration (FR-MAP-01)."""
        ...

    async def get_service_area(self, scope: RegionScope, id: str) -> ServiceArea: ...

    async def upsert_service_area(
        self, scope: RegionScope, data: ServiceAreaIn, id: str | None = None
    ) -> ServiceArea: ...

    # ------------------------------------------------------------ live
    async def get_live_snapshot(self, scope: RegionScope) -> LiveSnapshot:
        """Vehicles, live states, active calls and the latest events."""
        ...

    async def get_route_paths(
        self, scope: RegionScope, vehicle_ids: Sequence[str]
    ) -> list[VehicleRoutePath]:
        """The road path of each named vehicle's planned route, from where it is now
        (capability route_paths, D-191). Vehicles that are unknown, not simulated or outside
        the scope are left out; the order follows vehicle_ids."""
        ...

    def stream_events(self, scope: RegionScope) -> AsyncIterator[LiveMessage]:
        """The live stream for one region (an async generator, requirements 7.3).

        First a snapshot message (the same body as get_live_snapshot), then
        positions, event and call_update messages as they happen, filtered to the
        scope. It never ends on its own; the caller stops it by closing it.
        kpi_tick and ping messages are added by the WebSocket endpoint.
        """
        ...

    # ------------------------------------------------------------ calls and trips
    async def list_calls(self, scope: RegionScope, q: Query) -> Page[Call]:
        """Calls, newest first, with their display labels (passenger, vehicle)."""
        ...

    async def estimate_call(self, scope: RegionScope, data: CallIn) -> CallEstimate:
        """What dispatch would do with this call now (FR-CS-02), without registering it.

        The same checks as create_call apply (ProviderValidationError per field).
        """
        ...

    async def create_call(self, scope: RegionScope, data: CallIn, actor: Actor) -> Call:
        """Register a call for a rider (status requested; created_by_user_id = the actor)."""
        ...

    async def cancel_call(self, scope: RegionScope, id: str, reason: str, actor: Actor) -> Call:
        """Cancel an open call on the rider's behalf (cancelled_rider, cancel_reason = reason).

        ProviderValidationError not_cancellable once the rider is on board or the call ended.
        """
        ...

    async def list_trips(self, scope: RegionScope, q: Query) -> Page[Trip]: ...

    async def get_trip_replay(
        self, scope: RegionScope, vehicle_id: str, start: datetime, end: datetime
    ) -> TripReplay: ...

    # ------------------------------------------------------------ planning and rules
    async def list_schedules(
        self, scope: RegionScope, operator_id: str
    ) -> list[ScheduleVersion]: ...

    async def get_schedule(self, scope: RegionScope, operator_id: str, on: date) -> Schedule: ...

    async def create_schedule(
        self, scope: RegionScope, data: ScheduleIn, actor: Actor
    ) -> ScheduleVersion:
        """Store a new schedule version (FR-OPS-04): from data.effective_from on it is the
        operator's schedule, and the dispatch system follows it. Every vehicle must be one
        of the operator's (unknown_vehicle on blocks.<n>.vehicle_id)."""
        ...

    async def get_operating_rules(self, scope: RegionScope) -> list[OperatingRules]:
        """The stored rules of the region's operators (operator accounts: only their own).

        An operator without an entry follows the defaults (requirements 9.1).
        """
        ...

    async def update_operating_rules(
        self, scope: RegionScope, operator_id: str, data: OperatingRulesIn, actor: Actor
    ) -> OperatingRules:
        """Store an operator's rules (created on first save; updated_by = the actor).

        New dispatch decisions use them from now on; calls already assigned keep theirs.
        """
        ...

    # ------------------------------------------------------------ analytics
    async def get_kpis(self, scope: RegionScope, start: datetime, end: datetime) -> KpiSet: ...

    async def get_charts(self, scope: RegionScope, start: datetime, end: datetime) -> StatsCharts:
        """The Statistics charts for [start, end) (FR-STAT-04).

        Over the same calls as the KPIs: by outcome, pooled or solo, by hour of day and by
        day, in the region's time zone.
        """
        ...

    # ------------------------------------------------------------ riders (M2 UI)
    async def list_passengers(self, scope: RegionScope, q: Query) -> Page[Passenger]:
        """Riders of the region with their contact details in full (the API masks them)."""
        ...

    async def get_passenger(self, scope: RegionScope, id: str) -> Passenger: ...

    async def create_passenger(
        self, scope: RegionScope, data: PassengerIn, actor: Actor
    ) -> Passenger:
        """Register a rider for a phone-in call (signup_type staff_registered, FR-CS-02)."""
        ...

    async def list_inquiries(self, scope: RegionScope, q: Query) -> Page[Inquiry]:
        """Riders' inquiries, newest first, with the rider's public ID and nickname."""
        ...

    async def get_inquiry(self, scope: RegionScope, id: str) -> Inquiry: ...

    async def answer_inquiry(
        self, scope: RegionScope, id: str, answer: str, actor: Actor
    ) -> Inquiry:
        """Store staff's answer (status answered; answered_by and answered_at updated)."""
        ...

    # ------------------------------------------------------------ rider-app content (M2)
    async def publish_content(
        self, scope: RegionScope, kind: ContentKind, items: list[ContentItem]
    ) -> None:
        """Send the rider app its new list of one kind (banners, spot bubbles or popups):
        exactly these items, in this order, each shown in its language and publish window.
        The list replaces the one published before. Content itself is console data (D-145);
        only Publish goes through the provider (FR-APP-01)."""
        ...

    # ------------------------------------------------------------ service suspensions (M2)
    async def list_suspensions(self, scope: RegionScope, q: Query) -> Page[ServiceSuspension]:
        """Planned pauses of service (FR-ADM-02). Filters: status (planned, active, ended:
        by the region's today against date_from and date_to), inactive_type, scope_type.
        q searches the title. Sort: date_from, created_at. Default order: the latest period
        first (date_from descending), then the newest registration."""
        ...

    async def get_suspension(self, scope: RegionScope, id: str) -> ServiceSuspension: ...

    async def upsert_suspension(
        self, scope: RegionScope, data: SuspensionIn, actor: Actor, id: str | None = None
    ) -> ServiceSuspension:
        """Create (id None) or replace a suspension. Problems (all at once): those of
        data.problems(), and targets that are not the region's service areas, stops or
        vehicles (target_ids.<n>, unknown_target). The dispatch system respects it from then
        on: no new calls at suspended stops, none for suspended vehicles (FR-ADM-02)."""
        ...

    async def suspensions_in_effect(self, scope: RegionScope) -> list[ServiceSuspension]:
        """The suspensions in effect right now (dates, weekdays and time window in the
        region's local time), for the live dashboard (FR-ADM-03)."""
        ...
