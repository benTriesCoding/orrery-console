"""ExternalProvider: the future adapter to a real dispatch system (Milestone 3).

M1 ships this empty class (requirements 4.1): every contract method raises
NotImplementedError, which the API reports as HTTP 501. start() and close()
do nothing, so the app still boots with ORRERY_PROVIDER=external and /health shows
the provider as failing. docs/ARCHITECTURE.md (Phase 7) explains how to fill it in.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import date, datetime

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

_TODO = "ExternalProvider is not implemented yet (Milestone 3)"


class ExternalProvider:
    name = "external"

    async def start(self) -> None:
        """Nothing to start until the adapter exists."""

    async def close(self) -> None:
        """Nothing to close until the adapter exists."""

    async def capabilities(self) -> ProviderCapabilities:
        raise NotImplementedError(_TODO)

    async def health(self) -> ProviderHealth:
        raise NotImplementedError(_TODO)

    async def list_regions(self, scope: RegionScope) -> list[Region]:
        raise NotImplementedError(_TODO)

    async def list_operators(self, scope: RegionScope, q: Query) -> Page[Operator]:
        raise NotImplementedError(_TODO)

    async def get_operator(self, scope: RegionScope, id: str) -> Operator:
        raise NotImplementedError(_TODO)

    async def upsert_operator(
        self, scope: RegionScope, data: OperatorIn, id: str | None = None
    ) -> Operator:
        raise NotImplementedError(_TODO)

    async def list_vehicles(self, scope: RegionScope, q: Query) -> Page[Vehicle]:
        raise NotImplementedError(_TODO)

    async def get_vehicle(self, scope: RegionScope, id: str) -> Vehicle:
        raise NotImplementedError(_TODO)

    async def upsert_vehicle(
        self, scope: RegionScope, data: VehicleIn, id: str | None = None
    ) -> Vehicle:
        raise NotImplementedError(_TODO)

    async def set_vehicle_status(
        self, scope: RegionScope, id: str, status: VehicleStatus
    ) -> Vehicle:
        raise NotImplementedError(_TODO)

    async def list_drivers(self, scope: RegionScope, q: Query) -> Page[Driver]:
        raise NotImplementedError(_TODO)

    async def get_driver(self, scope: RegionScope, id: str) -> Driver:
        raise NotImplementedError(_TODO)

    async def upsert_driver(
        self, scope: RegionScope, data: DriverIn, id: str | None = None
    ) -> Driver:
        raise NotImplementedError(_TODO)

    async def list_stops(self, scope: RegionScope, q: Query) -> Page[Stop]:
        raise NotImplementedError(_TODO)

    async def get_stop(self, scope: RegionScope, id: str) -> Stop:
        raise NotImplementedError(_TODO)

    async def upsert_stop(self, scope: RegionScope, data: StopIn, id: str | None = None) -> Stop:
        raise NotImplementedError(_TODO)

    async def list_service_areas(self, scope: RegionScope, q: Query) -> Page[ServiceArea]:
        raise NotImplementedError(_TODO)

    async def get_service_area(self, scope: RegionScope, id: str) -> ServiceArea:
        raise NotImplementedError(_TODO)

    async def upsert_service_area(
        self, scope: RegionScope, data: ServiceAreaIn, id: str | None = None
    ) -> ServiceArea:
        raise NotImplementedError(_TODO)

    async def get_live_snapshot(self, scope: RegionScope) -> LiveSnapshot:
        raise NotImplementedError(_TODO)

    async def get_route_paths(
        self, scope: RegionScope, vehicle_ids: Sequence[str]
    ) -> list[VehicleRoutePath]:
        raise NotImplementedError(_TODO)

    def stream_events(self, scope: RegionScope) -> AsyncIterator[LiveMessage]:
        raise NotImplementedError(_TODO)

    async def list_calls(self, scope: RegionScope, q: Query) -> Page[Call]:
        raise NotImplementedError(_TODO)

    async def estimate_call(self, scope: RegionScope, data: CallIn) -> CallEstimate:
        raise NotImplementedError(_TODO)

    async def create_call(self, scope: RegionScope, data: CallIn, actor: Actor) -> Call:
        raise NotImplementedError(_TODO)

    async def cancel_call(self, scope: RegionScope, id: str, reason: str, actor: Actor) -> Call:
        raise NotImplementedError(_TODO)

    async def list_trips(self, scope: RegionScope, q: Query) -> Page[Trip]:
        raise NotImplementedError(_TODO)

    async def get_trip_replay(
        self, scope: RegionScope, vehicle_id: str, start: datetime, end: datetime
    ) -> TripReplay:
        raise NotImplementedError(_TODO)

    async def list_schedules(self, scope: RegionScope, operator_id: str) -> list[ScheduleVersion]:
        raise NotImplementedError(_TODO)

    async def get_schedule(self, scope: RegionScope, operator_id: str, on: date) -> Schedule:
        raise NotImplementedError(_TODO)

    async def create_schedule(
        self, scope: RegionScope, data: ScheduleIn, actor: Actor
    ) -> ScheduleVersion:
        raise NotImplementedError(_TODO)

    async def get_operating_rules(self, scope: RegionScope) -> list[OperatingRules]:
        raise NotImplementedError(_TODO)

    async def update_operating_rules(
        self, scope: RegionScope, operator_id: str, data: OperatingRulesIn, actor: Actor
    ) -> OperatingRules:
        raise NotImplementedError(_TODO)

    async def get_kpis(self, scope: RegionScope, start: datetime, end: datetime) -> KpiSet:
        raise NotImplementedError(_TODO)

    async def get_charts(self, scope: RegionScope, start: datetime, end: datetime) -> StatsCharts:
        raise NotImplementedError(_TODO)

    async def list_passengers(self, scope: RegionScope, q: Query) -> Page[Passenger]:
        raise NotImplementedError(_TODO)

    async def get_passenger(self, scope: RegionScope, id: str) -> Passenger:
        raise NotImplementedError(_TODO)

    async def create_passenger(
        self, scope: RegionScope, data: PassengerIn, actor: Actor
    ) -> Passenger:
        raise NotImplementedError(_TODO)

    async def list_inquiries(self, scope: RegionScope, q: Query) -> Page[Inquiry]:
        raise NotImplementedError(_TODO)

    async def get_inquiry(self, scope: RegionScope, id: str) -> Inquiry:
        raise NotImplementedError(_TODO)

    async def answer_inquiry(
        self, scope: RegionScope, id: str, answer: str, actor: Actor
    ) -> Inquiry:
        raise NotImplementedError(_TODO)

    async def publish_content(
        self, scope: RegionScope, kind: ContentKind, items: list[ContentItem]
    ) -> None:
        raise NotImplementedError(_TODO)

    async def list_suspensions(self, scope: RegionScope, q: Query) -> Page[ServiceSuspension]:
        raise NotImplementedError(_TODO)

    async def get_suspension(self, scope: RegionScope, id: str) -> ServiceSuspension:
        raise NotImplementedError(_TODO)

    async def upsert_suspension(
        self, scope: RegionScope, data: SuspensionIn, actor: Actor, id: str | None = None
    ) -> ServiceSuspension:
        raise NotImplementedError(_TODO)

    async def suspensions_in_effect(self, scope: RegionScope) -> list[ServiceSuspension]:
        raise NotImplementedError(_TODO)
