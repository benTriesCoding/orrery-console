"""MockProvider: implements the provider contract on the local database + simulator.

Phase 4 adds the simulator (started in start(), stopped in close(); D-024), the live
snapshot and stream, the KPIs (requirements 6.3) and the list methods the live dashboard needs
(stops, service areas, calls, trips). Phase 5 adds the operator list, vehicles (list,
get, create, update, status) and the trip history search with display labels; Phase 6
adds operator get, create and update (names unique in the region, code name_taken),
drivers (list, get, create, update incl. deactivation; codes unknown_operator and
unknown_vehicle), the trip replay of one vehicle (FR-OPS-05..08) and the schedules: their
versions and the one in effect on a day (FR-OPS-01..03, read-only). Phase 8 adds the
operating rules: read, and saved per operator (FR-OPS-15); a save reaches the running
simulation at its next tick (runtime.update_rules). Passengers can be listed (filters,
search by ID, nickname, phone digits or email) and read one by one, and calls carry display
labels (the rider's public ID, nickname and phone last 4; the vehicle's name and plate).
Staff register riders and calls for phone-in riders, see the estimated wait first and
cancel open calls (FR-CS-02/03); calls are stored and handed to the running simulation in
one step (runtime.engine_for), and dispatched like any other call. Riders' inquiries (written
by the simulation, FR-CS-04) are listed, read and answered by staff.
Every method not implemented yet raises NotSupportedError (HTTP 501).

Vehicle writes (P-3, FR-FLEET-02/03): the operator must exist in the region and be the
caller's own for operator accounts; the plate must match the region's plate pattern and,
like the display name, be unique in the region. Problems are ProviderValidationErrors
with codes unknown_operator, plate_pattern, plate_taken and name_taken. After a write
the running simulation is told to re-read the vehicle (FR-FLEET-04, runtime.py).

Live data (R-4, FR-SIM-08): the simulation runtime publishes one RegionUpdate per
region and tick on the provider's event bus; every stream_events() call subscribes
to it and turns the updates into WebSocket messages for its scope.

Scope (D-033): every method works in exactly one region from the RegionScope; a region
the caller may not see, or that does not exist, raises NotFoundError (404). Operator
accounts (scope.operator_id) see only their own vehicles and what those vehicles do.
"""

import contextlib
import re
import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker, new_id, utcnow
from app.core.masking import phone_last4
from app.live.bus import EventBus
from app.providers.errors import NotFoundError, ProviderValidationError
from app.providers.mock.kpis import compute_charts, compute_kpis
from app.providers.mock.mapping import row_call, row_event, row_trip
from app.providers.mock.models import (
    CallRow,
    DriverRow,
    EventRow,
    InquiryRow,
    OperatingRulesRow,
    OperatorRow,
    PassengerRow,
    RegionRow,
    ScheduleBlockRow,
    ScheduleRow,
    ServiceAreaRow,
    StopRow,
    SuspensionRow,
    TripCallRow,
    TripRow,
    VehicleLiveStateRow,
    VehicleRow,
)
from app.providers.mock.runtime import OPEN_STATUSES, RegionUpdate, SimulationRuntime
from app.providers.mock.world_loader import load_suspensions, sim_suspension
from app.schemas.admin import ServiceSuspension, SuspensionIn
from app.schemas.content import ContentItem
from app.schemas.enums import (
    AreaKind,
    BookingType,
    CallStatus,
    ContentKind,
    EventType,
    SignupType,
    SortDirection,
    StopCallType,
    StopStatus,
    SuspensionScopeType,
    SuspensionStatus,
    VehicleStatus,
)
from app.schemas.fleet import Driver, DriverIn, Operator, OperatorIn, Vehicle, VehicleIn
from app.schemas.health import HealthStatus
from app.schemas.live import (
    CallUpdateMessage,
    EventMessage,
    LiveDriver,
    LiveMessage,
    LiveSnapshot,
    PositionsMessage,
    SnapshotMessage,
    VehicleLiveState,
    VehicleRoutePath,
)
from app.schemas.network import ServiceArea, ServiceAreaIn, Stop, StopIn
from app.schemas.operations import (
    Call,
    CallEstimate,
    CallIn,
    OperatingRules,
    OperatingRulesIn,
    Schedule,
    ScheduleBlock,
    ScheduleIn,
    ScheduleVersion,
    TimedPoint,
    Trip,
    TripReplay,
)
from app.schemas.problem import FieldError
from app.schemas.provider import ProviderCapabilities, ProviderHealth
from app.schemas.query import Actor, Page, Query, RegionScope
from app.schemas.region import Region
from app.schemas.riders import Inquiry, Passenger, PassengerIn
from app.schemas.stats import KpiSet, StatsCharts
from simulator import geo
from simulator import kinds as sim
from simulator.demand import CallPlan
from simulator.dispatch import QUOTE_WINDOW_S, quote_window
from simulator.engine import Engine
from simulator.suspensions import Suspensions
from simulator.world import SimRules

# Calls registered by staff (FR-CS-02): a reservation between 30 minutes and 7 days ahead.
RESERVATION_MIN_AHEAD = timedelta(minutes=30)
RESERVATION_MAX_AHEAD = timedelta(days=7)
CANCELLABLE = (CallStatus.REQUESTED, CallStatus.ASSIGNED, CallStatus.WAITING_PICKUP)
# Calls tabs (FR-CS-01): what each "stage" filter value covers.
FINISHED = (
    CallStatus.COMPLETED,
    CallStatus.CANCELLED_RIDER,
    CallStatus.CANCELLED_SYSTEM,
    CallStatus.NO_SHOW,
)
PHONE_LIKE = re.compile(r"[\d\s()+\-]+")  # text that may be a phone number
RECENT_EVENTS = 50  # requirements 7.2: the snapshot carries the last 50 events
# The trip replay's timeline (FR-OPS-07): what happens at a stop, in the order it happens
# (events of the same second are sorted this way: arrive, riders off, riders on, depart).
REPLAY_EVENTS = (
    EventType.VEHICLE_ARRIVED,
    EventType.PASSENGER_ALIGHTED,
    EventType.PASSENGER_BOARDED,
    EventType.VEHICLE_DEPARTED,
)

# Sortable columns per list (the API whitelists the same names).
OPERATOR_SORT: Mapping[str, Any] = {
    "name": OperatorRow.name,
    "registered_at": OperatorRow.registered_at,
}
TRIP_SORT: Mapping[str, Any] = {
    "started_at": TripRow.started_at,
    "distance_m": TripRow.distance_m,
}
DRIVER_SORT: Mapping[str, Any] = {
    "name": DriverRow.name,
    "registered_at": DriverRow.registered_at,
}
PASSENGER_SORT: Mapping[str, Any] = {
    "signed_up_at": PassengerRow.signed_up_at,
    "public_id": PassengerRow.public_id,
    "nickname": PassengerRow.nickname,
}
VEHICLE_SORT: Mapping[str, Any] = {
    "display_name": VehicleRow.display_name,
    "plate_number": VehicleRow.plate_number,
    "model_year": VehicleRow.model_year,
    "capacity": VehicleRow.capacity,
    "status": VehicleRow.status,
    "registered_at": VehicleRow.registered_at,
}

# Service areas list by kind in this order (requirements 5.3), not alphabetically.
AREA_KIND_ORDER: Mapping[AreaKind, int] = {kind: index for index, kind in enumerate(AreaKind)}


class MockProvider:
    name = "mock"

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker  # tests pass their own; the app uses the default
        self._settings = settings
        self.runtime: SimulationRuntime | None = None
        self.bus: EventBus[RegionUpdate] = EventBus()
        # What the (imaginary) rider app shows: the last list published per region and kind.
        self.published: dict[tuple[str, ContentKind], list[ContentItem]] = {}

    def _session(self) -> AsyncSession:
        return (self._sessionmaker or get_sessionmaker())()

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Start the simulator (unless SIM_ENABLED=false); any backfill runs in the background."""
        settings = self._settings or get_settings()
        if not settings.sim_enabled:
            return
        runtime = SimulationRuntime(
            self._sessionmaker or get_sessionmaker(),
            seed=settings.sim_seed,
            speed=settings.sim_speed,
            backfill_days=settings.sim_backfill_days,
            calls_per_day=settings.sim_calls_per_day,
        )
        self.use_runtime(runtime)
        await runtime.start()

    def use_runtime(self, runtime: SimulationRuntime) -> None:
        """Publish the runtime's updates on this provider's bus (tests pass their own runtime)."""
        self.runtime = runtime
        runtime.add_listener(self.bus.publish)

    async def close(self) -> None:
        if self.runtime is not None:
            self.runtime.remove_listener(self.bus.publish)
            await self.runtime.stop()
            self.runtime = None

    # ------------------------------------------------------------ meta
    async def capabilities(self) -> ProviderCapabilities:
        # Reflects what the mock supports by the end of M1; updated as features land.
        return ProviderCapabilities(
            live_stream=True,
            trip_replay=True,
            kpis=True,
            write_operators=True,
            write_vehicles=True,
            write_drivers=True,
            write_stops=True,
            write_calls=True,
            write_schedules=True,
            write_operating_rules=True,
            write_service_areas=True,
            write_inquiries=True,
            publish_content=True,
            write_suspensions=True,
            route_paths=True,
        )

    async def health(self) -> ProviderHealth:
        started = time.perf_counter()
        try:
            async with self._session() as session:
                regions = await session.scalar(select(func.count()).select_from(RegionRow))
        except Exception as exc:
            return ProviderHealth(
                provider=self.name, status=HealthStatus.ERROR, detail=type(exc).__name__
            )
        latency = round((time.perf_counter() - started) * 1000, 2)
        if not regions:
            return ProviderHealth(
                provider=self.name,
                status=HealthStatus.DEGRADED,
                latency_ms=latency,
                detail="no regions seeded; run: python -m app.seed",
            )
        return ProviderHealth(provider=self.name, status=HealthStatus.OK, latency_ms=latency)

    # ------------------------------------------------------------ regions and reference data
    async def list_regions(self, scope: RegionScope) -> list[Region]:
        statement = select(RegionRow).order_by(RegionRow.code)
        if not scope.all_regions:
            statement = statement.where(RegionRow.id.in_(scope.region_ids))
        async with self._session() as session:
            rows = (await session.scalars(statement)).all()
        return [Region.model_validate(row) for row in rows]

    async def list_operators(self, scope: RegionScope, q: Query) -> Page[Operator]:
        """Operators of the region by name; operator accounts see only their own.

        Sort: name, registered_at. q searches the name.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(OperatorRow).where(OperatorRow.region_id == region.id)
            if scope.operator_id is not None:
                statement = statement.where(OperatorRow.id == scope.operator_id)
            statement = _search(statement, q, {"name": OperatorRow.name})
            order = [*_order(q, OPERATOR_SORT), OperatorRow.name, OperatorRow.id]
            return await _page(session, statement.order_by(*order), q, Operator.model_validate)

    async def get_operator(self, scope: RegionScope, id: str) -> Operator:
        async with self._session() as session:
            region = await _region(session, scope)
            return Operator.model_validate(await _operator_row(session, scope, region, id))

    async def upsert_operator(
        self, scope: RegionScope, data: OperatorIn, id: str | None = None
    ) -> Operator:
        """Create (id None; active) or update an operator. Names are unique in the region.

        Operator accounts may only update their own operator; anything else is not found.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            if id is None and scope.operator_id is not None:
                raise NotFoundError("operator", "new")  # operator accounts cannot add operators
            row = await _operator_row(session, scope, region, id) if id is not None else None
            taken = select(OperatorRow.id).where(
                OperatorRow.region_id == region.id, OperatorRow.name == data.name
            )
            if row is not None:
                taken = taken.where(OperatorRow.id != row.id)
            if await session.scalar(taken.limit(1)) is not None:
                raise ProviderValidationError(
                    [
                        FieldError(
                            field="name", message="Already used in this region", code="name_taken"
                        )
                    ]
                )
            values = data.model_dump(mode="json")
            now = utcnow()
            if row is None:
                row = OperatorRow(
                    id=new_id(),
                    region_id=region.id,
                    is_active=True,
                    registered_at=now,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
                session.add(row)
            else:
                changed = False
                for name, value in values.items():
                    if getattr(row, name) != value:
                        setattr(row, name, value)
                        changed = True
                if changed:
                    row.updated_at = now
            await session.flush()
            operator = Operator.model_validate(row)
            await session.commit()
        return operator

    # ------------------------------------------------------------ fleet
    async def list_vehicles(self, scope: RegionScope, q: Query) -> Page[Vehicle]:
        """Vehicles by display name; operator accounts see only their own.

        Filters: operator_id, status (one or a list). Sort: display_name, plate_number,
        model_year, capacity, status, registered_at. q searches display_name and
        plate_number (q_field picks one).
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(VehicleRow).where(VehicleRow.region_id == region.id)
            if scope.operator_id is not None:
                statement = statement.where(VehicleRow.operator_id == scope.operator_id)
            for name in ("operator_id", "status"):
                statement = _filter(statement, getattr(VehicleRow, name), q.filters.get(name))
            statement = _search(
                statement,
                q,
                {"display_name": VehicleRow.display_name, "plate_number": VehicleRow.plate_number},
            )
            order = [*_order(q, VEHICLE_SORT), VehicleRow.display_name, VehicleRow.id]
            return await _page(session, statement.order_by(*order), q, Vehicle.model_validate)

    async def get_vehicle(self, scope: RegionScope, id: str) -> Vehicle:
        async with self._session() as session:
            region = await _region(session, scope)
            return Vehicle.model_validate(await _vehicle_row(session, scope, region, id))

    async def upsert_vehicle(
        self, scope: RegionScope, data: VehicleIn, id: str | None = None
    ) -> Vehicle:
        """Create (id None; status active) or update a vehicle. Status is not changed here."""
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _vehicle_row(session, scope, region, id) if id is not None else None
            await _check_vehicle(session, scope, region, data, row.id if row else None)
            values = data.model_dump(mode="json")
            now = utcnow()
            if row is None:
                row = VehicleRow(
                    id=new_id(),
                    region_id=region.id,
                    status=VehicleStatus.ACTIVE.value,
                    registered_at=now,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
                session.add(row)
            else:
                for name, value in values.items():
                    setattr(row, name, value)
                row.updated_at = now
            await session.flush()
            vehicle = Vehicle.model_validate(row)
            await session.commit()
        self._sync_vehicle(vehicle)
        return vehicle

    async def set_vehicle_status(
        self, scope: RegionScope, id: str, status: VehicleStatus
    ) -> Vehicle:
        """Activate, send to maintenance or deactivate (FR-FLEET-04)."""
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _vehicle_row(session, scope, region, id)
            if row.status != status.value:
                row.status = status.value
                row.updated_at = utcnow()
                await session.flush()
            vehicle = Vehicle.model_validate(row)
            await session.commit()
        self._sync_vehicle(vehicle)
        return vehicle

    def _sync_vehicle(self, vehicle: Vehicle) -> None:
        """Tell the running simulation to re-read this vehicle (no simulation: nothing to do)."""
        if self.runtime is not None:
            self.runtime.request_vehicle_sync(vehicle.region_id, vehicle.id)

    async def list_drivers(self, scope: RegionScope, q: Query) -> Page[Driver]:
        """Drivers by name; operator accounts see only their own operator's drivers.

        Filters: operator_id, is_active. Sort: name, registered_at. q searches the name.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(DriverRow).where(DriverRow.region_id == region.id)
            if scope.operator_id is not None:
                statement = statement.where(DriverRow.operator_id == scope.operator_id)
            for name in ("operator_id", "is_active"):
                statement = _filter(statement, getattr(DriverRow, name), q.filters.get(name))
            statement = _search(statement, q, {"name": DriverRow.name})
            order = [*_order(q, DRIVER_SORT), DriverRow.name, DriverRow.id]
            return await _page(session, statement.order_by(*order), q, Driver.model_validate)

    async def get_driver(self, scope: RegionScope, id: str) -> Driver:
        async with self._session() as session:
            region = await _region(session, scope)
            return Driver.model_validate(await _driver_row(session, scope, region, id))

    async def upsert_driver(
        self, scope: RegionScope, data: DriverIn, id: str | None = None
    ) -> Driver:
        """Create (id None) or update a driver (FR-FLEET-11; is_active false deactivates).

        The live simulation re-reads the driver's old and new default vehicle, so the live
        map and new trips show the change (a vehicle's driver is the active driver whose
        default vehicle it is).
        """
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _driver_row(session, scope, region, id) if id is not None else None
            await _check_driver(session, scope, region, data)
            touched = {row.default_vehicle_id} if row is not None else set()
            values = data.model_dump(mode="json")
            now = utcnow()
            if row is None:
                row = DriverRow(
                    id=new_id(),
                    region_id=region.id,
                    registered_at=now,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
                session.add(row)
            else:
                changed = False
                for name, value in values.items():
                    if getattr(row, name) != value:
                        setattr(row, name, value)
                        changed = True
                if changed:
                    row.updated_at = now
            await session.flush()
            driver = Driver.model_validate(row)
            await session.commit()
        if self.runtime is not None:
            for vehicle_id in (touched | {driver.default_vehicle_id}) - {None}:
                self.runtime.request_vehicle_sync(driver.region_id, str(vehicle_id))
        return driver

    # ------------------------------------------------------------ network
    async def list_stops(self, scope: RegionScope, q: Query) -> Page[Stop]:
        """Stops, by default in code order (DJ1, DJ2, ... DJ10).

        Filters: call_type, category, status. Sort: code, call_type, status (ties in code
        order).
        q searches the code and the name in every language; q_field "code" or "name"
        searches only that one.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(StopRow).where(StopRow.region_id == region.id)
            for name in ("call_type", "category", "status"):
                statement = _filter(statement, getattr(StopRow, name), q.filters.get(name))
            if q.q:
                text = f"%{q.q.strip().lower()}%"
                searched = {
                    "code": func.lower(StopRow.code).like(text),
                    "name": StopRow.search_text.like(text),
                }
                if q.q_field in searched:
                    statement = statement.where(searched[q.q_field])
                else:
                    statement = statement.where(or_(*searched.values()))
            order: list[Any] = []
            for spec in q.sort:
                descending = spec.direction == SortDirection.DESC
                if spec.field == "code":
                    columns: list[Any] = [func.length(StopRow.code), StopRow.code]
                elif spec.field in ("call_type", "status"):
                    columns = [getattr(StopRow, spec.field)]
                else:
                    continue  # the API whitelists sort fields; ignore anything else
                order += [column.desc() if descending else column for column in columns]
            order += [func.length(StopRow.code), StopRow.code]
            return await _page(session, statement.order_by(*order), q, Stop.model_validate)

    async def get_stop(self, scope: RegionScope, id: str) -> Stop:
        async with self._session() as session:
            region = await _region(session, scope)
            return Stop.model_validate(await _stop_row(session, region, id))

    async def upsert_stop(self, scope: RegionScope, data: StopIn, id: str | None = None) -> Stop:
        """Create (id None) or update a stop (FR-MAP-07): moved, renamed, another call type
        or status. The code is unique in the region, ignoring case (code_taken); the service
        area must be one of the region's (unknown_area). The running simulation re-reads the
        region's stops at its next tick (runtime.request_stops_sync): new calls use the new
        and moved stops, and inactive stops get none."""
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _stop_row(session, region, id) if id is not None else None
            taken = await session.scalar(
                select(StopRow.id).where(
                    StopRow.region_id == region.id,
                    func.lower(StopRow.code) == data.code.lower(),
                    StopRow.id != (row.id if row is not None else ""),
                )
            )
            if taken is not None:
                raise ProviderValidationError.for_field(
                    "code", "Already used in this region", "code_taken"
                )
            if data.service_area_id is not None:
                area = await session.get(ServiceAreaRow, data.service_area_id)
                if area is None or area.region_id != region.id:
                    raise ProviderValidationError.for_field(
                        "service_area_id", "Not a service area of this region", "unknown_area"
                    )
            values = data.model_dump(mode="json")
            names = list(data.name.values()) + list((data.direction_label or {}).values())
            values["search_text"] = " ".join(names).lower()
            now = utcnow()
            if row is None:
                row = StopRow(
                    id=new_id(), region_id=region.id, created_at=now, updated_at=now, **values
                )
                session.add(row)
            else:
                changed = False
                for name, value in values.items():
                    if getattr(row, name) != value:
                        setattr(row, name, value)
                        changed = True
                if changed:
                    row.updated_at = now
            await session.flush()
            stop = Stop.model_validate(row)
            await session.commit()
        if self.runtime is not None:
            self.runtime.request_stops_sync(stop.region_id)
        return stop

    async def list_service_areas(self, scope: RegionScope, q: Query) -> Page[ServiceArea]:
        """Service areas, by default by kind (boundary, green zone, restricted, other), then
        in registration order.

        Filter: kind (one or a list). Sort: kind, created_at. q searches the name in every
        language and the description (q_field "name" or "description" picks one). A region
        has a handful of areas, so they are filtered, sorted and paged here rather than in
        SQL (names are JSON).
        """
        async with self._session() as session:
            region = await _region(session, scope)
            rows = (
                await session.scalars(
                    select(ServiceAreaRow).where(ServiceAreaRow.region_id == region.id)
                )
            ).all()
        areas = [ServiceArea.model_validate(row) for row in rows]
        kinds = q.filters.get("kind")
        if kinds:
            wanted = set(kinds) if isinstance(kinds, list) else {kinds}
            areas = [area for area in areas if area.kind.value in wanted]
        if q.q:
            text = q.q.strip().lower()
            searched: dict[str, Callable[[ServiceArea], str]] = {
                "name": lambda area: " ".join(area.name.values()),
                "description": lambda area: area.description or "",
            }
            fields = [searched[q.q_field]] if q.q_field in searched else list(searched.values())
            areas = [area for area in areas if any(text in f(area).lower() for f in fields)]
        areas.sort(key=lambda area: (AREA_KIND_ORDER[area.kind], area.created_at, area.id))
        for spec in reversed(q.sort):  # a stable sort per spec, the first spec last
            descending = spec.direction == SortDirection.DESC
            if spec.field == "kind":
                areas.sort(key=lambda area: AREA_KIND_ORDER[area.kind], reverse=descending)
            elif spec.field == "created_at":
                # Areas registered at the same moment keep one order, whatever order the
                # database returned them in (D-187).
                areas.sort(key=lambda area: (area.created_at, area.id), reverse=descending)
        return Page[ServiceArea](
            items=areas[q.offset : q.offset + q.page_size],
            total=len(areas),
            page=q.page,
            page_size=q.page_size,
        )

    async def get_service_area(self, scope: RegionScope, id: str) -> ServiceArea:
        async with self._session() as session:
            region = await _region(session, scope)
            return ServiceArea.model_validate(await _area_row(session, region, id))

    async def upsert_service_area(
        self, scope: RegionScope, data: ServiceAreaIn, id: str | None = None
    ) -> ServiceArea:
        """Create (id None) or update a service area; every field is stored as sent.

        Nothing in the simulation depends on the areas (FR-SIM-05: vehicles drive between
        stops), so there is nothing to tell it.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _area_row(session, region, id) if id is not None else None
            values = data.model_dump(mode="json")
            now = utcnow()
            if row is None:
                row = ServiceAreaRow(
                    id=new_id(), region_id=region.id, created_at=now, updated_at=now, **values
                )
                session.add(row)
            else:
                changed = False
                for name, value in values.items():
                    if getattr(row, name) != value:
                        setattr(row, name, value)
                        changed = True
                if changed:
                    row.updated_at = now
            await session.flush()
            area = ServiceArea.model_validate(row)
            await session.commit()
        return area

    # ------------------------------------------------------------ service suspensions
    def _now(self) -> datetime:
        """The simulation's "now" while it runs (it may run faster than the clock)."""
        return self.runtime.clock.now() if self.runtime is not None else utcnow()

    async def list_suspensions(self, scope: RegionScope, q: Query) -> Page[ServiceSuspension]:
        """Suspensions of the region (operator accounts see them all: they pause the
        shared network). Status is planned, active or ended by the region's today."""
        async with self._session() as session:
            region = await _region(session, scope)
            today = _local_today(region, self._now())
            statement = select(SuspensionRow).where(SuspensionRow.region_id == region.id)
            status = q.filters.get("status")
            if status == SuspensionStatus.PLANNED:
                statement = statement.where(SuspensionRow.date_from > today)
            elif status == SuspensionStatus.ACTIVE:
                statement = statement.where(
                    SuspensionRow.date_from <= today, SuspensionRow.date_to >= today
                )
            elif status == SuspensionStatus.ENDED:
                statement = statement.where(SuspensionRow.date_to < today)
            for name in ("inactive_type", "scope_type"):
                statement = _filter(statement, getattr(SuspensionRow, name), q.filters.get(name))
            statement = _search(statement, q, {"title": SuspensionRow.title})
            order = _order(
                q, {"date_from": SuspensionRow.date_from, "created_at": SuspensionRow.created_at}
            )
            order += [
                SuspensionRow.date_from.desc(),
                SuspensionRow.created_at.desc(),
                SuspensionRow.id,
            ]
            return await _page(
                session,
                statement.order_by(*order),
                q,
                lambda row: _suspension_schema(row, today),
            )

    async def get_suspension(self, scope: RegionScope, id: str) -> ServiceSuspension:
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _suspension_row(session, region, id)
            return _suspension_schema(row, _local_today(region, self._now()))

    async def upsert_suspension(
        self, scope: RegionScope, data: SuspensionIn, actor: Actor, id: str | None = None
    ) -> ServiceSuspension:
        """Create (id None) or replace a suspension (FR-ADM-02); the running simulation
        reads the region's suspensions again at its next tick."""
        async with self._session() as session:
            region = await _region(session, scope)
            row = await _suspension_row(session, region, id) if id is not None else None
            errors = data.problems()
            errors += await _unknown_targets(session, region, data)
            if errors:
                raise ProviderValidationError(errors)
            values = data.model_dump(mode="json")
            values["date_from"], values["date_to"] = data.date_from, data.date_to
            now = utcnow()
            if row is None:
                row = SuspensionRow(
                    id=new_id(),
                    region_id=region.id,
                    created_by=actor.user_id,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
                session.add(row)
            else:
                for name, value in values.items():
                    setattr(row, name, value)
                row.updated_at = now
            await session.flush()
            suspension = _suspension_schema(row, _local_today(region, self._now()))
            await session.commit()
        if self.runtime is not None:
            self.runtime.request_suspensions_sync(suspension.region_id)
        return suspension

    async def suspensions_in_effect(self, scope: RegionScope) -> list[ServiceSuspension]:
        """Suspensions in effect at the simulation's "now" (FR-ADM-03)."""
        async with self._session() as session:
            region = await _region(session, scope)
            now = self._now()
            today = _local_today(region, now)
            rows = (
                await session.scalars(
                    select(SuspensionRow)
                    .where(
                        SuspensionRow.region_id == region.id,
                        SuspensionRow.date_from <= today,
                        SuspensionRow.date_to >= today - timedelta(days=1),  # "25:00" windows
                    )
                    .order_by(SuspensionRow.date_from, SuspensionRow.created_at)
                )
            ).all()
        local = now.astimezone(ZoneInfo(region.timezone))
        return [_suspension_schema(row, today) for row in rows if sim_suspension(row).covers(local)]

    # ------------------------------------------------------------ live
    async def get_live_snapshot(self, scope: RegionScope) -> LiveSnapshot:
        async with self._session() as session:
            region = await _region(session, scope)
            vehicles_query = select(VehicleRow).where(
                VehicleRow.region_id == region.id, VehicleRow.status == VehicleStatus.ACTIVE
            )
            if scope.operator_id is not None:
                vehicles_query = vehicles_query.where(VehicleRow.operator_id == scope.operator_id)
            vehicles = (
                await session.scalars(vehicles_query.order_by(VehicleRow.display_name))
            ).all()
            vehicle_ids = [vehicle.id for vehicle in vehicles]

            states = (
                await session.scalars(
                    select(VehicleLiveStateRow).where(
                        VehicleLiveStateRow.vehicle_id.in_(vehicle_ids)
                    )
                )
            ).all()
            driver_ids = {state.driver_id for state in states if state.driver_id}
            drivers = (
                await session.scalars(
                    select(DriverRow).where(DriverRow.id.in_(driver_ids)).order_by(DriverRow.name)
                )
            ).all()

            calls_query = select(CallRow).where(
                CallRow.region_id == region.id, CallRow.status.in_(OPEN_STATUSES)
            )
            events_query = select(EventRow).where(EventRow.region_id == region.id)
            if scope.operator_id is not None:
                calls_query = calls_query.where(CallRow.vehicle_id.in_(vehicle_ids))
                events_query = events_query.where(EventRow.vehicle_id.in_(vehicle_ids))
            calls = (await session.scalars(calls_query.order_by(CallRow.requested_at))).all()
            events = (
                await session.scalars(
                    events_query.order_by(EventRow.ts.desc(), EventRow.id.desc()).limit(
                        RECENT_EVENTS
                    )
                )
            ).all()

        order = {vehicle_id: index for index, vehicle_id in enumerate(vehicle_ids)}
        return LiveSnapshot(
            region_id=region.id,
            ts=datetime.now(UTC),
            vehicles=[Vehicle.model_validate(vehicle) for vehicle in vehicles],
            live_states=[
                VehicleLiveState.model_validate(state, from_attributes=True)
                for state in sorted(states, key=lambda state: order[state.vehicle_id])
            ],
            drivers=[LiveDriver(id=driver.id, name=driver.name) for driver in drivers],
            active_calls=[row_call(call) for call in calls],
            recent_events=[row_event(event) for event in events],
        )

    async def get_route_paths(
        self, scope: RegionScope, vehicle_ids: Sequence[str]
    ) -> list[VehicleRoutePath]:
        """From the running simulation: the rest of each vehicle's current leg, then the
        road path between its planned stops (D-191). Nothing without a running simulation."""
        wanted = list(dict.fromkeys(vehicle_ids))
        async with self._session() as session:
            region = await _region(session, scope)  # 404 first, even when nothing is asked
            query = select(VehicleRow.id).where(
                VehicleRow.region_id == region.id, VehicleRow.id.in_(wanted)
            )
            if scope.operator_id is not None:
                query = query.where(VehicleRow.operator_id == scope.operator_id)
            allowed = set((await session.scalars(query)).all())
        paths: list[VehicleRoutePath] = []
        async with self._engine(region.id) as engine:
            if engine is None:
                return paths
            for vehicle_id in wanted:
                found = engine.planned_path(vehicle_id) if vehicle_id in allowed else None
                if found is None:
                    continue
                stop_ids, points = found
                paths.append(
                    VehicleRoutePath(
                        vehicle_id=vehicle_id,
                        planned_stop_ids=list(stop_ids),
                        path=geo.encode_polyline(points),
                    )
                )
        return paths

    async def stream_events(self, scope: RegionScope) -> AsyncIterator[LiveMessage]:
        """A snapshot, then call updates, events and positions as the simulation runs.

        The bus is subscribed before the snapshot is read, so nothing that happens in
        between is lost; events already in the snapshot are not sent again. Positions
        only carry the vehicles whose state changed since the last message.
        """
        async with self._session() as session:
            region = await _region(session, scope)
        own = await self._own_vehicle_ids(scope, region.id)

        def visible(vehicle_id: str | None) -> bool:
            return own is None or vehicle_id in own

        with self.bus.subscribe() as subscription:
            snapshot = await self.get_live_snapshot(scope)
            yield SnapshotMessage(ts=snapshot.ts, data=snapshot)
            sent_events = {event.id for event in snapshot.recent_events}
            last_states = {state.vehicle_id: _state_key(state) for state in snapshot.live_states}
            while True:
                update = await subscription.get()
                if update.region_id != region.id:
                    continue
                if update.fleet_changed:
                    # A vehicle joined or left (FR-FLEET-04): start over from a fresh snapshot.
                    own = await self._own_vehicle_ids(scope, region.id)
                    snapshot = await self.get_live_snapshot(scope)
                    yield SnapshotMessage(ts=snapshot.ts, data=snapshot)
                    sent_events = {event.id for event in snapshot.recent_events}
                    last_states = {s.vehicle_id: _state_key(s) for s in snapshot.live_states}
                    continue
                for call in update.calls:
                    if visible(call.vehicle_id):
                        yield CallUpdateMessage(ts=update.ts, data=call)
                for event in update.events:
                    if visible(event.vehicle_id) and event.id not in sent_events:
                        yield EventMessage(ts=update.ts, data=event)
                moved = []
                for state in update.states:
                    key = _state_key(state)
                    if visible(state.vehicle_id) and last_states.get(state.vehicle_id) != key:
                        last_states[state.vehicle_id] = key
                        moved.append(state)
                if moved:
                    yield PositionsMessage(ts=update.ts, data=moved)

    async def _own_vehicle_ids(self, scope: RegionScope, region_id: str) -> set[str] | None:
        """The operator account's vehicle IDs in the region (None: no operator limit)."""
        if scope.operator_id is None:
            return None
        async with self._session() as session:
            statement = _own_vehicles(scope).where(VehicleRow.region_id == region_id)
            return set((await session.scalars(statement)).all())

    # ------------------------------------------------------------ calls and trips
    async def list_calls(self, scope: RegionScope, q: Query) -> Page[Call]:
        """Newest first, with labels. Period: requested_at.

        Filters: status (one or a list), booking_type, channel, vehicle_id, passenger_id,
        operator_id (the vehicle's operator) and stage, the Calls tabs (FR-CS-01):
        "in_progress" (open, except reservations not yet under way), "reserved"
        (reservations still requested or assigned) and "completed" (ended in any way).
        q searches the rider's public ID, nickname or phone digits and the vehicle's name;
        q_field "passenger", "nickname", "phone" or "vehicle" only that.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(CallRow).where(CallRow.region_id == region.id)
            statement = _period(statement, CallRow.requested_at, q)
            for name in ("status", "booking_type", "channel", "vehicle_id", "passenger_id"):
                statement = _filter(statement, getattr(CallRow, name), q.filters.get(name))
            operator_id = q.filters.get("operator_id")
            if operator_id:
                statement = statement.where(
                    CallRow.vehicle_id.in_(
                        select(VehicleRow.id).where(VehicleRow.operator_id == operator_id)
                    )
                )
            statement = _call_stage(statement, q.filters.get("stage"))
            statement = _search_calls(statement, q)
            if scope.operator_id is not None:
                statement = statement.where(CallRow.vehicle_id.in_(_own_vehicles(scope)))
            statement = statement.order_by(CallRow.requested_at.desc(), CallRow.id)
            rows, total = await _fetch(session, statement, q)
            calls = await _labelled_calls(session, rows)
        return Page[Call](items=calls, total=total, page=q.page, page_size=q.page_size)

    @contextlib.asynccontextmanager
    async def _engine(self, region_id: str) -> AsyncIterator[Engine | None]:
        """The region's running simulation while it is paused (None: nothing simulates)."""
        if self.runtime is None:
            yield None
            return
        async with self.runtime.engine_for(region_id) as engine:
            yield engine

    async def estimate_call(self, scope: RegionScope, data: CallIn) -> CallEstimate:
        """The vehicle, wait and pickup window dispatch would give an on-demand call now
        (FR-CS-02, D-194); for a reservation, its window if the time has room."""
        async with self._session() as session:
            region = await _region(session, scope)
            async with self._engine(region.id) as engine:
                now = engine.now if engine is not None else utcnow()
                await _check_call(session, region, data, now)
                if data.booking_type == BookingType.RESERVATION and data.reserved_for:
                    _check_reservation_room(engine, data)
                    window = timedelta(seconds=QUOTE_WINDOW_S)
                    return CallEstimate(  # dispatched shortly before its time
                        available=True,
                        pickup_window_from=data.reserved_for,
                        pickup_window_until=data.reserved_for + window,
                    )
                found = (
                    engine.estimate(data.pickup_stop_id, data.dropoff_stop_id, data.party_size)
                    if engine is not None
                    else None
                )
            if found is None:
                return CallEstimate(available=False)
            vehicle = await session.get(VehicleRow, found.vehicle_id)
            start, until = quote_window(found.pickup_eta)
            return CallEstimate(
                available=True,
                est_wait_s=found.est_wait_s,
                vehicle_id=found.vehicle_id,
                vehicle_name=vehicle.display_name if vehicle else None,
                pickup_window_from=start,
                pickup_window_until=until,
            )

    async def create_call(self, scope: RegionScope, data: CallIn, actor: Actor) -> Call:
        """Store the call (requested, at the simulation's current time) and hand it to the
        running simulation, which dispatches it like any other call. Staff calls are never
        drawn a rider cancellation or a no-show."""
        async with self._session() as session:
            region = await _region(session, scope)
            async with self._engine(region.id) as engine:
                now = engine.now if engine is not None else utcnow()
                rider = await _check_call(session, region, data, now)
                if data.booking_type == BookingType.RESERVATION:
                    _check_reservation_room(engine, data)
                row = CallRow(
                    id=new_id(),
                    region_id=region.id,
                    passenger_id=rider.id,
                    booking_type=data.booking_type.value,
                    channel=data.channel.value,
                    requested_at=now,
                    reserved_for=data.reserved_for,
                    pickup_stop_id=data.pickup_stop_id,
                    dropoff_stop_id=data.dropoff_stop_id,
                    party_size=data.party_size,
                    status=CallStatus.REQUESTED.value,
                    created_by_user_id=actor.user_id,
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
                await session.commit()
                if engine is not None:
                    engine.submit(_staff_plan(row, rider.public_id), call_id=row.id)
            (call,) = await _labelled_calls(session, [row])
        return call

    async def cancel_call(self, scope: RegionScope, id: str, reason: str, actor: Actor) -> Call:
        """Cancel on the rider's behalf (FR-CS-03): requested, assigned or vehicle on the way."""
        async with self._session() as session:
            region = await _region(session, scope)
            row = await session.get(CallRow, id)
            if row is None or row.region_id != region.id:
                raise NotFoundError("call", id)
            if scope.operator_id is not None and not await _is_own_vehicle(
                session, scope, row.vehicle_id
            ):
                raise NotFoundError("call", id)
            async with self._engine(region.id) as engine:
                if row.status not in CANCELLABLE or (
                    engine is not None and engine.cancel(row.id, reason) is None
                ):
                    raise ProviderValidationError(
                        [
                            FieldError(
                                field="status",
                                message="This call can no longer be cancelled",
                                code="not_cancellable",
                            )
                        ]
                    )
                row.status = CallStatus.CANCELLED_RIDER.value
                row.cancel_reason = reason
                row.updated_at = utcnow()
                await session.commit()
            (call,) = await _labelled_calls(session, [row])
        return call

    async def list_trips(self, scope: RegionScope, q: Query) -> Page[Trip]:
        """Trips (one leg each, D-064), newest first. Period: started_at.

        Filters: vehicle_id, operator_id. Sort: started_at, distance_m. q searches
        (FR-OPS-10) the departure and arrival stop (code or name in any language), the
        public IDs of the riders on board, and the driver's name; q_field "stop",
        "passenger" or "driver" searches only that. Each trip carries the vehicle,
        operator and driver names and the riders' public IDs (FR-OPS-11).
        """
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(TripRow).where(TripRow.region_id == region.id)
            statement = _period(statement, TripRow.started_at, q)
            statement = _filter(statement, TripRow.vehicle_id, q.filters.get("vehicle_id"))
            statement = _filter(statement, TripRow.operator_id, q.filters.get("operator_id"))
            if scope.operator_id is not None:
                statement = statement.where(TripRow.operator_id == scope.operator_id)
            statement = _search_trips(statement, q)
            order = [*_order(q, TRIP_SORT), TripRow.started_at.desc(), TripRow.id]
            trips, total = await _fetch(session, statement.order_by(*order), q)
            labels = await _trip_labels(session, trips)
        return Page[Trip](
            items=[row_trip(trip, **labels[trip.id]) for trip in trips],
            total=total,
            page=q.page,
            page_size=q.page_size,
        )

    async def get_trip_replay(
        self, scope: RegionScope, vehicle_id: str, start: datetime, end: datetime
    ) -> TripReplay:
        """One vehicle in [start, end) (FR-OPS-05..08).

        Trips: every trip of the vehicle that overlaps the window, oldest first, with labels;
        path, drivers and distance come from those trips (counted in full). Events: the
        vehicle's arrivals, alightings, boardings and departures in the window, in the
        order they happened (REPLAY_EVENTS breaks ties within a second). Operator
        accounts only see their own vehicles (another operator's is not found).
        """
        async with self._session() as session:
            region = await _region(session, scope)
            vehicle = await _vehicle_row(session, scope, region, vehicle_id)
            statement = select(TripRow).where(
                TripRow.region_id == region.id,
                TripRow.vehicle_id == vehicle.id,
                TripRow.started_at < end,
                TripRow.ended_at > start,
            )
            if scope.operator_id is not None:
                statement = statement.where(TripRow.operator_id == scope.operator_id)
            rows = list((await session.scalars(statement.order_by(TripRow.started_at))).all())
            labels = await _trip_labels(session, rows)
            events = (
                await session.scalars(
                    select(EventRow).where(
                        EventRow.region_id == region.id,
                        EventRow.vehicle_id == vehicle.id,
                        EventRow.ts >= start,
                        EventRow.ts < end,
                        EventRow.type.in_([kind.value for kind in REPLAY_EVENTS]),
                    )
                )
            ).all()
        order = {kind.value: index for index, kind in enumerate(REPLAY_EVENTS)}
        events = sorted(events, key=lambda event: (event.ts, order[event.type], event.id))
        trips = [row_trip(row, **labels[row.id]) for row in rows]
        drivers = list(dict.fromkeys(trip.driver_id for trip in trips if trip.driver_id))
        return TripReplay(
            vehicle_id=vehicle.id,
            start=start,
            end=end,
            path=[point for trip in trips for point in _timed_path(trip)],
            trips=trips,
            events=[row_event(event) for event in events],
            driver_ids=drivers,
            distance_m=sum(trip.distance_m for trip in trips),
        )

    # ------------------------------------------------------------ planning and rules
    async def list_schedules(self, scope: RegionScope, operator_id: str) -> list[ScheduleVersion]:
        """The operator's schedule versions (drafts left out), newest effective date first.

        Operator accounts may only ask for their own operator; anything else is not found.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            operator = await _operator_row(session, scope, region, operator_id)
            rows = (await session.scalars(_schedule_versions(region.id, operator.id))).all()
            return [ScheduleVersion.model_validate(row) for row in rows]

    async def get_schedule(self, scope: RegionScope, operator_id: str, on: date) -> Schedule:
        """The operator's schedule in effect on the day `on`: the version with the latest
        effective date not after it. Blocks in weekday, then start-time order, only for
        vehicles the operator still has (a vehicle moved to another operator drops out)."""
        async with self._session() as session:
            region = await _region(session, scope)
            operator = await _operator_row(session, scope, region, operator_id)
            row = await session.scalar(
                _schedule_versions(region.id, operator.id)
                .where(ScheduleRow.effective_from <= on)
                .limit(1)
            )
            if row is None:
                raise NotFoundError("schedule", f"{operator_id} on {on.isoformat()}")
            blocks = await session.scalars(
                select(ScheduleBlockRow)
                .join(VehicleRow, VehicleRow.id == ScheduleBlockRow.vehicle_id)
                .where(
                    ScheduleBlockRow.schedule_id == row.id,
                    VehicleRow.operator_id == operator.id,
                )
                .order_by(
                    ScheduleBlockRow.weekday,
                    ScheduleBlockRow.start_time,
                    ScheduleBlockRow.vehicle_id,
                )
            )
            return Schedule(
                **ScheduleVersion.model_validate(row).model_dump(),
                blocks=[ScheduleBlock.model_validate(block) for block in blocks],
            )

    async def create_schedule(
        self, scope: RegionScope, data: ScheduleIn, actor: Actor
    ) -> ScheduleVersion:
        """Store a new active schedule version (FR-OPS-04). Earlier active versions of the
        operator that take effect on or before it are marked superseded, so the new one is
        the schedule from its effective date. The running simulation re-reads the operator's
        vehicles at its next tick, so they follow the new blocks at once if it is already in
        effect (a version in effect later is picked up when the simulation next loads)."""
        async with self._session() as session:
            region = await _region(session, scope)
            operator = await _operator_row(session, scope, region, data.operator_id)
            vehicle_ids = set(
                (
                    await session.scalars(
                        select(VehicleRow.id).where(
                            VehicleRow.region_id == region.id,
                            VehicleRow.operator_id == operator.id,
                        )
                    )
                ).all()
            )
            errors = [
                FieldError(
                    field=f"blocks.{index}.vehicle_id",
                    message="Not a vehicle of this operator",
                    code="unknown_vehicle",
                )
                for index, block in enumerate(data.blocks)
                if block.vehicle_id not in vehicle_ids
            ]
            if errors:
                raise ProviderValidationError(errors[:20])
            now = utcnow()
            earlier = (
                await session.scalars(
                    select(ScheduleRow).where(
                        ScheduleRow.region_id == region.id,
                        ScheduleRow.operator_id == operator.id,
                        ScheduleRow.status == "active",
                        ScheduleRow.effective_from <= data.effective_from,
                    )
                )
            ).all()
            for old in earlier:
                old.status = "superseded"
                old.updated_at = now
            row = ScheduleRow(
                id=new_id(),
                region_id=region.id,
                fleet_type=data.fleet_type.value,
                operator_id=operator.id,
                effective_from=data.effective_from,
                timezone=region.timezone,
                source_file_name=data.source_file_name,
                registered_at=now,
                status="active",
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            await session.flush()
            session.add_all(
                ScheduleBlockRow(
                    id=new_id(),
                    region_id=region.id,
                    schedule_id=row.id,
                    vehicle_id=block.vehicle_id,
                    weekday=block.weekday,
                    start_time=block.start_time,
                    end_time=block.end_time,
                    kind=block.kind.value,
                    created_at=now,
                    updated_at=now,
                )
                for block in data.blocks
            )
            await session.flush()
            version = ScheduleVersion.model_validate(row)
            await session.commit()
        if self.runtime is not None:
            for vehicle_id in sorted(vehicle_ids):
                self.runtime.request_vehicle_sync(region.id, vehicle_id)
        return version

    async def get_operating_rules(self, scope: RegionScope) -> list[OperatingRules]:
        """The stored rules of the region's operators, by operator name; operator accounts
        get only their own. Operators without a row follow the requirements 9.1 defaults."""
        async with self._session() as session:
            region = await _region(session, scope)
            statement = (
                select(OperatingRulesRow)
                .join(OperatorRow, OperatorRow.id == OperatingRulesRow.operator_id)
                .where(OperatingRulesRow.region_id == region.id)
                .order_by(OperatorRow.name, OperatorRow.id)
            )
            if scope.operator_id is not None:
                statement = statement.where(OperatingRulesRow.operator_id == scope.operator_id)
            rows = (await session.scalars(statement)).all()
            return [OperatingRules.model_validate(row) for row in rows]

    async def update_operating_rules(
        self, scope: RegionScope, operator_id: str, data: OperatingRulesIn, actor: Actor
    ) -> OperatingRules:
        """Create (first save) or update the operator's rules (FR-OPS-15).

        A save that changes nothing leaves the row as it is (updated_at and updated_by
        too). The running simulation dispatches with the new rules from its next tick.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            operator = await _operator_row(session, scope, region, operator_id)
            row = await session.scalar(
                select(OperatingRulesRow).where(OperatingRulesRow.operator_id == operator.id)
            )
            values = data.model_dump()
            now = utcnow()
            if row is None:
                row = OperatingRulesRow(
                    id=new_id(),
                    region_id=region.id,
                    operator_id=operator.id,
                    updated_by=actor.user_id,
                    created_at=now,
                    updated_at=now,
                    **values,
                )
                session.add(row)
            elif any(getattr(row, name) != value for name, value in values.items()):
                for name, value in values.items():
                    setattr(row, name, value)
                row.updated_by = actor.user_id
                row.updated_at = now
            await session.flush()
            rules = OperatingRules.model_validate(row)
            await session.commit()
        if self.runtime is not None:
            self.runtime.update_rules(
                rules.region_id,
                rules.operator_id,
                SimRules(max_wait_s=rules.max_wait_s, max_detour_pct=rules.max_detour_pct),
            )
        return rules

    # ------------------------------------------------------------ analytics
    async def get_kpis(self, scope: RegionScope, start: datetime, end: datetime) -> KpiSet:
        """KPIs for [start, end) as defined in requirements 6.3 (see kpis.py)."""
        async with self._session() as session:
            region = await _region(session, scope)
            return await compute_kpis(session, region, scope, start, end, datetime.now(UTC))

    async def get_charts(self, scope: RegionScope, start: datetime, end: datetime) -> StatsCharts:
        """The Statistics charts for [start, end) (FR-STAT-04, see kpis.py)."""
        async with self._session() as session:
            region = await _region(session, scope)
            return await compute_charts(session, region, scope, start, end)

    # ------------------------------------------------------------ riders
    async def list_passengers(self, scope: RegionScope, q: Query) -> Page[Passenger]:
        """Riders of the region, newest sign-up first (FR-PAX-01). Contact data in full.

        Filters: signup_type, is_minor, status. Period: signed_up_at. Sort: signed_up_at,
        public_id, nickname. q searches the public ID, nickname, phone (by its digits, so
        "1234" and "010 0000 1234" both find "010-0000-1234"; searching every field, only
        when q looks like a phone number) and email; q_field "public_id", "nickname",
        "phone" or "email" searches only that one.
        """
        async with self._session() as session:
            region = await _region(session, scope)
            narrowed = bool(q.q) or q.period_start is not None or q.period_end is not None
            narrowed = narrowed or any(
                q.filters.get(name) is not None for name in ("signup_type", "is_minor", "status")
            )
            # A search or filter has to look at every rider of the region. Reading the table
            # straight through is then several times faster than walking the region's index
            # and fetching each row from it, which SQLite does for a plain region_id = ...
            # (D-185). `region_id || ''` keeps the same meaning but is not looked up in the
            # index. The plain list keeps the index: it gives the order and deep pages.
            region_match = (
                PassengerRow.region_id.concat("") if narrowed else PassengerRow.region_id
            ) == region.id
            statement = select(PassengerRow).where(region_match)
            for name in ("signup_type", "is_minor", "status"):
                statement = _filter(statement, getattr(PassengerRow, name), q.filters.get(name))
            statement = _period(statement, PassengerRow.signed_up_at, q)
            statement = _search_passengers(statement, q)
            # Both descending, so the index (region_id, signed_up_at, public_id) gives the
            # whole order read backwards (D-185).
            order = [
                *_order(q, PASSENGER_SORT),
                PassengerRow.signed_up_at.desc(),
                PassengerRow.public_id.desc(),
            ]
            return await _page(session, statement.order_by(*order), q, Passenger.model_validate)

    async def get_passenger(self, scope: RegionScope, id: str) -> Passenger:
        async with self._session() as session:
            region = await _region(session, scope)
            row = await session.get(PassengerRow, id)
            if row is None or row.region_id != region.id:
                raise NotFoundError("passenger", id)
            return Passenger.model_validate(row)

    async def list_inquiries(self, scope: RegionScope, q: Query) -> Page[Inquiry]:
        """Newest first (FR-CS-04). Period: created_at. Filters: type, status, passenger_id.
        q searches the title or the rider's public ID; q_field "title" or "passenger"."""
        async with self._session() as session:
            region = await _region(session, scope)
            statement = select(InquiryRow).where(InquiryRow.region_id == region.id)
            for name in ("type", "status", "passenger_id"):
                statement = _filter(statement, getattr(InquiryRow, name), q.filters.get(name))
            statement = _period(statement, InquiryRow.created_at, q)
            if q.q:
                text = f"%{q.q.strip().lower()}%"
                matches = {
                    "title": func.lower(InquiryRow.title).like(text),
                    "passenger": InquiryRow.passenger_id.in_(
                        select(PassengerRow.id).where(func.lower(PassengerRow.public_id).like(text))
                    ),
                }
                statement = statement.where(
                    matches[q.q_field] if q.q_field in matches else or_(*matches.values())
                )
            statement = statement.order_by(InquiryRow.created_at.desc(), InquiryRow.id)
            rows, total = await _fetch(session, statement, q)
            inquiries = await _labelled_inquiries(session, rows)
        return Page[Inquiry](items=inquiries, total=total, page=q.page, page_size=q.page_size)

    async def get_inquiry(self, scope: RegionScope, id: str) -> Inquiry:
        async with self._session() as session:
            row = await _inquiry_row(session, scope, id)
            (inquiry,) = await _labelled_inquiries(session, [row])
        return inquiry

    async def answer_inquiry(
        self, scope: RegionScope, id: str, answer: str, actor: Actor
    ) -> Inquiry:
        """Store or replace the answer; the inquiry becomes answered by `actor`, now."""
        async with self._session() as session:
            row = await _inquiry_row(session, scope, id)
            now = utcnow()
            row.answer = answer
            row.status = "answered"
            row.answered_by = actor.user_id
            row.answered_at = now
            row.updated_at = now
            await session.commit()
            (inquiry,) = await _labelled_inquiries(session, [row])
        return inquiry

    async def publish_content(
        self, scope: RegionScope, kind: ContentKind, items: list[ContentItem]
    ) -> None:
        """There is no rider app in the demo: the list is kept in memory (lost on restart)."""
        async with self._session() as session:
            region = await _region(session, scope)
        self.published[(region.id, kind)] = list(items)

    async def create_passenger(
        self, scope: RegionScope, data: PassengerIn, actor: Actor
    ) -> Passenger:
        """A new rider with the next public ID of the region (e.g. DJ000301), active,
        staff_registered. A phone number already registered in the region is refused."""
        async with self._session() as session:
            region = await _region(session, scope)
            digits = re.sub(r"\D", "", data.phone)
            plain_phone = func.replace(func.replace(PassengerRow.phone, "-", ""), " ", "")
            taken = await session.scalar(
                select(PassengerRow.id)
                .where(PassengerRow.region_id == region.id, plain_phone == digits)
                .limit(1)
            )
            if taken is not None:
                raise ProviderValidationError(
                    [FieldError(field="phone", message="Already registered", code="phone_taken")]
                )
            last = await session.scalar(
                select(func.max(PassengerRow.public_id)).where(
                    PassengerRow.region_id == region.id,
                    PassengerRow.public_id.like(f"{region.code}%"),
                )
            )
            number = int(last[len(region.code) :]) + 1 if last else 1
            now = utcnow()
            row = PassengerRow(
                id=new_id(),
                region_id=region.id,
                public_id=f"{region.code}{number:06d}",
                signup_type=SignupType.STAFF_REGISTERED.value,
                signed_up_at=now,
                status="active",
                created_at=now,
                updated_at=now,
                **data.model_dump(),
            )
            session.add(row)
            await session.flush()
            passenger = Passenger.model_validate(row)
            await session.commit()
        return passenger


# ---------------------------------------------------------------- query helpers


async def _region(session: AsyncSession, scope: RegionScope) -> RegionRow:
    """The scope's single region; NotFoundError if it does not exist or is out of scope."""
    region_id = scope.target_region_id
    region = await session.get(RegionRow, region_id)
    if region is None or not scope.allows_region(region.id):
        raise NotFoundError("region", region_id)
    return region


async def _stop_row(session: AsyncSession, region: RegionRow, stop_id: str) -> StopRow:
    row = await session.get(StopRow, stop_id)
    if row is None or row.region_id != region.id:
        raise NotFoundError("stop", stop_id)
    return row


async def _area_row(session: AsyncSession, region: RegionRow, area_id: str) -> ServiceAreaRow:
    row = await session.get(ServiceAreaRow, area_id)
    if row is None or row.region_id != region.id:
        raise NotFoundError("service_area", area_id)
    return row


async def _suspension_row(session: AsyncSession, region: RegionRow, id: str) -> SuspensionRow:
    row = await session.get(SuspensionRow, id)
    if row is None or row.region_id != region.id:
        raise NotFoundError("suspension", id)
    return row


def _local_today(region: RegionRow, now: datetime) -> date:
    return now.astimezone(ZoneInfo(region.timezone)).date()


def _suspension_schema(row: SuspensionRow, today: date) -> ServiceSuspension:
    """The stored suspension with its status on the region's `today`."""
    if today < row.date_from:
        status = SuspensionStatus.PLANNED
    elif today > row.date_to:
        status = SuspensionStatus.ENDED
    else:
        status = SuspensionStatus.ACTIVE
    return ServiceSuspension.model_validate(
        {
            name: getattr(row, name)
            for name in (*SuspensionIn.model_fields, "id", "region_id", "created_by")
        }
        | {"created_at": row.created_at, "updated_at": row.updated_at, "status": status}
    )


_TARGET_TABLES: dict[SuspensionScopeType, Any] = {
    SuspensionScopeType.SERVICE_AREA: ServiceAreaRow,
    SuspensionScopeType.STOP: StopRow,
    SuspensionScopeType.VEHICLE: VehicleRow,
}


async def _unknown_targets(
    session: AsyncSession, region: RegionRow, data: SuspensionIn
) -> list[FieldError]:
    """Targets that are not the region's service areas, stops or vehicles."""
    table = _TARGET_TABLES.get(data.scope_type)
    if table is None or not data.target_ids:
        return []
    known = set(
        (
            await session.scalars(
                select(table.id).where(table.region_id == region.id, table.id.in_(data.target_ids))
            )
        ).all()
    )
    return [
        FieldError(
            field=f"target_ids.{index}",
            message="Not one of this region's",
            code="unknown_target",
        )
        for index, target in enumerate(data.target_ids)
        if target not in known
    ]


def _schedule_versions(region_id: str, operator_id: str) -> Select[ScheduleRow]:
    """The operator's schedules other than drafts, newest effective date first."""
    return (
        select(ScheduleRow)
        .where(
            ScheduleRow.region_id == region_id,
            ScheduleRow.operator_id == operator_id,
            ScheduleRow.status != "draft",
        )
        .order_by(ScheduleRow.effective_from.desc(), ScheduleRow.registered_at.desc())
    )


async def _operator_row(
    session: AsyncSession, scope: RegionScope, region: RegionRow, operator_id: str
) -> OperatorRow:
    """The operator; NotFoundError if missing, in another region or (operator accounts) not
    their own."""
    row = await session.get(OperatorRow, operator_id)
    if row is None or row.region_id != region.id or not scope.allows_operator(row.id):
        raise NotFoundError("operator", operator_id)
    return row


async def _driver_row(
    session: AsyncSession, scope: RegionScope, region: RegionRow, driver_id: str
) -> DriverRow:
    """The driver; NotFoundError if missing, in another region or another operator's."""
    row = await session.get(DriverRow, driver_id)
    if row is None or row.region_id != region.id or not scope.allows_operator(row.operator_id):
        raise NotFoundError("driver", driver_id)
    return row


async def _check_driver(
    session: AsyncSession, scope: RegionScope, region: RegionRow, data: DriverIn
) -> None:
    """The operator must be in the region (and the caller's own, for operator accounts); the
    default vehicle, if any, must be one of that operator's vehicles in the region."""
    errors: list[FieldError] = []
    operator = await session.get(OperatorRow, data.operator_id)
    if (
        operator is None
        or operator.region_id != region.id
        or not scope.allows_operator(operator.id)
    ):
        errors.append(
            FieldError(field="operator_id", message="Unknown operator", code="unknown_operator")
        )
    if data.default_vehicle_id is not None:
        vehicle = await session.get(VehicleRow, data.default_vehicle_id)
        if (
            vehicle is None
            or vehicle.region_id != region.id
            or vehicle.operator_id != data.operator_id
        ):
            errors.append(
                FieldError(
                    field="default_vehicle_id",
                    message="Choose a vehicle of the driver's operator",
                    code="unknown_vehicle",
                )
            )
    if errors:
        raise ProviderValidationError(errors)


async def _vehicle_row(
    session: AsyncSession, scope: RegionScope, region: RegionRow, vehicle_id: str
) -> VehicleRow:
    """The vehicle; NotFoundError if missing, in another region or another operator's."""
    row = await session.get(VehicleRow, vehicle_id)
    if row is None or row.region_id != region.id or not scope.allows_operator(row.operator_id):
        raise NotFoundError("vehicle", vehicle_id)
    return row


async def _check_vehicle(
    session: AsyncSession,
    scope: RegionScope,
    region: RegionRow,
    data: VehicleIn,
    vehicle_id: str | None,
) -> None:
    """The rules a vehicle schema cannot check alone (FR-FLEET-02/03); all problems at once."""
    errors: list[FieldError] = []
    operator = await session.get(OperatorRow, data.operator_id)
    if (
        operator is None
        or operator.region_id != region.id
        or not scope.allows_operator(operator.id)
    ):
        errors.append(
            FieldError(field="operator_id", message="Unknown operator", code="unknown_operator")
        )
    if region.plate_pattern and not re.fullmatch(region.plate_pattern, data.plate_number):
        errors.append(
            FieldError(
                field="plate_number",
                message="The plate number does not match this region's format",
                code="plate_pattern",
            )
        )
    for field, column, code in (
        ("plate_number", VehicleRow.plate_number, "plate_taken"),
        ("display_name", VehicleRow.display_name, "name_taken"),
    ):
        taken = select(VehicleRow.id).where(
            VehicleRow.region_id == region.id, column == getattr(data, field)
        )
        if vehicle_id is not None:
            taken = taken.where(VehicleRow.id != vehicle_id)
        if await session.scalar(taken.limit(1)) is not None:
            errors.append(FieldError(field=field, message="Already used in this region", code=code))
    if errors:
        raise ProviderValidationError(errors)


def _search_passengers(statement: Select[Any], q: Query) -> Select[Any]:
    """FR-PAX-01 search: public ID, nickname, phone digits, email (case-insensitive)."""
    if not q.q:
        return statement
    text = f"%{q.q.strip().lower()}%"
    digits = re.sub(r"\D", "", q.q)
    plain_phone = func.replace(func.replace(PassengerRow.phone, "-", ""), " ", "")
    matches: dict[str, Any] = {
        "public_id": func.lower(PassengerRow.public_id).like(text),
        "nickname": func.lower(PassengerRow.nickname).like(text),
        # Without any digit in q nothing can match a phone number.
        "phone": plain_phone.like(f"%{digits}%") if digits else false(),
        "email": func.lower(PassengerRow.email).like(text),
    }
    if q.q_field in matches:
        return statement.where(matches[q.q_field])
    if not PHONE_LIKE.fullmatch(q.q.strip()):
        # Searching everywhere, "DJ000001" must not find phones containing "000001".
        matches.pop("phone")
    return statement.where(or_(*matches.values()))


def _call_stage(statement: Select[Any], stage: object) -> Select[Any]:
    """The Calls tabs (FR-CS-01): in_progress, reserved or completed; anything else: all."""
    waiting = (CallStatus.REQUESTED.value, CallStatus.ASSIGNED.value)
    reserved = (CallRow.booking_type == BookingType.RESERVATION.value) & CallRow.status.in_(waiting)
    if stage == "in_progress":
        return statement.where(CallRow.status.in_(OPEN_STATUSES), ~reserved)
    if stage == "reserved":
        return statement.where(reserved)
    if stage == "completed":
        return statement.where(CallRow.status.in_([status.value for status in FINISHED]))
    return statement


def _search_calls(statement: Select[Any], q: Query) -> Select[Any]:
    """FR-CS-01 search: the rider's public ID, nickname or phone digits, the vehicle name."""
    if not q.q:
        return statement
    text = f"%{q.q.strip().lower()}%"
    digits = re.sub(r"\D", "", q.q)
    plain_phone = func.replace(func.replace(PassengerRow.phone, "-", ""), " ", "")
    riders = {
        "passenger": func.lower(PassengerRow.public_id).like(text),
        "nickname": func.lower(PassengerRow.nickname).like(text),
        "phone": plain_phone.like(f"%{digits}%") if digits else false(),
    }
    matches: dict[str, Any] = {
        name: CallRow.passenger_id.in_(select(PassengerRow.id).where(condition))
        for name, condition in riders.items()
    }
    matches["vehicle"] = CallRow.vehicle_id.in_(
        select(VehicleRow.id).where(func.lower(VehicleRow.display_name).like(text))
    )
    if q.q_field in matches:
        return statement.where(matches[q.q_field])
    if not PHONE_LIKE.fullmatch(q.q.strip()):
        matches.pop("phone")
    return statement.where(or_(*matches.values()))


async def _check_call(
    session: AsyncSession, region: RegionRow, data: CallIn, now: datetime
) -> PassengerRow:
    """The rules a staff call must follow (FR-CS-02), all problems at once; the rider."""
    errors: list[FieldError] = []

    def error(field: str, code: str, message: str, **params: str | int | float | bool) -> None:
        errors.append(FieldError(field=field, message=message, code=code, params=params or None))

    rider = await session.get(PassengerRow, data.passenger_id)
    if rider is None or rider.region_id != region.id:
        error("passenger_id", "unknown_passenger", "Choose a passenger of this region")
    elif rider.status != "active":
        error("passenger_id", "passenger_inactive", "This passenger cannot ride")
    stops = {}
    for field in ("pickup_stop_id", "dropoff_stop_id"):
        stop = await session.get(StopRow, getattr(data, field))
        if stop is None or stop.region_id != region.id or stop.status == StopStatus.INACTIVE:
            error(field, "unknown_stop", "Choose a stop of this region")
        else:
            stops[field] = stop
    if data.pickup_stop_id == data.dropoff_stop_id:
        error("dropoff_stop_id", "same_stop", "Pickup and drop-off must differ")
    pickup = stops.get("pickup_stop_id")
    wanted = (
        StopCallType.RESERVATION
        if data.booking_type == BookingType.RESERVATION
        else StopCallType.ON_DEMAND
    )
    if pickup is not None and pickup.call_type not in (wanted.value, StopCallType.BOTH.value):
        error("pickup_stop_id", "stop_call_type", "This stop does not take this kind of call")
    if data.booking_type == BookingType.RESERVATION:
        if data.reserved_for is None:
            error("reserved_for", "missing", "A reservation needs a time")
        elif data.reserved_for < now + RESERVATION_MIN_AHEAD:
            error(
                "reserved_for",
                "reservation_too_soon",
                "Too soon",
                min_minutes=int(RESERVATION_MIN_AHEAD.total_seconds() // 60),
            )
        elif data.reserved_for > now + RESERVATION_MAX_AHEAD:
            error(
                "reserved_for",
                "reservation_too_late",
                "Too far ahead",
                max_days=RESERVATION_MAX_AHEAD.days,
            )
    elif data.reserved_for is not None:
        error("reserved_for", "reservation_only", "Only reservations have a time")
    if not errors:
        errors += await _suspended_stops(session, region, data, stops, now)
    if errors or rider is None:
        raise ProviderValidationError(errors)
    return rider


async def _suspended_stops(
    session: AsyncSession,
    region: RegionRow,
    data: CallIn,
    stops: dict[str, StopRow],
    now: datetime,
) -> list[FieldError]:
    """A suspension in effect at the pickup time closes the pickup or drop-off (FR-ADM-02)."""
    suspensions = Suspensions(await load_suspensions(session, region.id), region.timezone)
    booking = sim.BookingType(data.booking_type.value)
    errors = []
    for field, stop in stops.items():
        found = suspensions.stop_suspension(
            stop.id, stop.service_area_id, booking, data.reserved_for or now
        )
        if found is not None:
            errors.append(
                FieldError(
                    field=field,
                    message="Service is suspended here",
                    code="service_suspended",
                    params={"title": found.title},
                )
            )
    return errors


def _check_reservation_room(engine: Engine | None, data: CallIn) -> None:
    """A reservation is booked only if the simulation has room at its time (D-194)."""
    if engine is None or data.reserved_for is None:
        return
    if not engine.reservation_open(data.reserved_for, data.party_size):
        raise ProviderValidationError(
            [
                FieldError(
                    field="reserved_for",
                    message="No room at this time",
                    code="reservation_full",
                )
            ]
        )


def _staff_plan(row: CallRow, public_id: str) -> CallPlan:
    """The simulator's view of a stored staff call; it will be served (no drawn outcome)."""
    return CallPlan(
        requested_at=row.requested_at,
        passenger_id=row.passenger_id,
        passenger_public_id=public_id,
        booking_type=sim.BookingType(row.booking_type),
        channel=sim.CallChannel(row.channel),
        reserved_for=row.reserved_for,
        pickup_stop_id=row.pickup_stop_id,
        dropoff_stop_id=row.dropoff_stop_id,
        party_size=row.party_size,
        outcome=sim.Outcome.SERVED,
        rider_cancel_after_s=None,
    )


async def _is_own_vehicle(
    session: AsyncSession, scope: RegionScope, vehicle_id: str | None
) -> bool:
    if vehicle_id is None:
        return False
    vehicle = await session.get(VehicleRow, vehicle_id)
    return vehicle is not None and scope.allows_operator(vehicle.operator_id)


async def _inquiry_row(session: AsyncSession, scope: RegionScope, inquiry_id: str) -> InquiryRow:
    """The inquiry; NotFoundError if missing or in another region."""
    region = await _region(session, scope)
    row = await session.get(InquiryRow, inquiry_id)
    if row is None or row.region_id != region.id:
        raise NotFoundError("inquiry", inquiry_id)
    return row


async def _labelled_inquiries(session: AsyncSession, rows: list[InquiryRow]) -> list[Inquiry]:
    """The inquiries with the rider's public ID and nickname (FR-CS-04 columns)."""
    riders = {
        row.id: row
        for row in (
            await session.scalars(
                select(PassengerRow).where(PassengerRow.id.in_({r.passenger_id for r in rows}))
            )
        ).all()
    }
    labelled = []
    for row in rows:
        rider = riders.get(row.passenger_id)
        labelled.append(
            Inquiry.model_validate(row).model_copy(
                update={
                    "passenger_public_id": rider.public_id if rider else None,
                    "passenger_nickname": rider.nickname if rider else None,
                }
            )
        )
    return labelled


async def _labelled_calls(session: AsyncSession, rows: list[CallRow]) -> list[Call]:
    """The calls with their labels: the rider's public ID, nickname and phone last 4 and the
    vehicle's name and plate, as they are now (FR-CS-01)."""
    passenger_ids = {row.passenger_id for row in rows}
    vehicle_ids = {row.vehicle_id for row in rows if row.vehicle_id}
    passengers = {
        row.id: row
        for row in (
            await session.scalars(select(PassengerRow).where(PassengerRow.id.in_(passenger_ids)))
        ).all()
    }
    vehicles = {
        row.id: row
        for row in (
            await session.scalars(select(VehicleRow).where(VehicleRow.id.in_(vehicle_ids)))
        ).all()
    }
    calls = []
    for row in rows:
        rider = passengers.get(row.passenger_id)
        vehicle = vehicles.get(row.vehicle_id) if row.vehicle_id else None
        calls.append(
            row_call(row).model_copy(
                update={
                    "passenger_public_id": rider.public_id if rider else None,
                    "passenger_nickname": rider.nickname if rider else None,
                    "passenger_phone_last4": phone_last4(rider.phone) if rider else None,
                    "vehicle_name": vehicle.display_name if vehicle else None,
                    "vehicle_plate": vehicle.plate_number if vehicle else None,
                }
            )
        )
    return calls


def _search_trips(statement: Select[Any], q: Query) -> Select[Any]:
    """FR-OPS-10 "DB search": stop (code or any-language name), passenger ID, driver name."""
    if not q.q:
        return statement
    text = f"%{q.q.strip().lower()}%"
    stops = select(StopRow.id).where(
        or_(StopRow.search_text.like(text), func.lower(StopRow.code).like(text))
    )
    # Nested from the few matching riders to their calls and trips: a join from every
    # trip_calls row was three times slower with 80,000 trips (D-182).
    matching_riders = select(PassengerRow.id).where(func.lower(PassengerRow.public_id).like(text))
    riders = select(TripCallRow.trip_id).where(
        TripCallRow.call_id.in_(select(CallRow.id).where(CallRow.passenger_id.in_(matching_riders)))
    )
    drivers = select(DriverRow.id).where(func.lower(DriverRow.name).like(text))
    matches = {
        "stop": or_(TripRow.from_stop_id.in_(stops), TripRow.to_stop_id.in_(stops)),
        "passenger": TripRow.id.in_(riders),
        "driver": TripRow.driver_id.in_(drivers),
    }
    if q.q_field in matches:
        return statement.where(matches[q.q_field])
    return statement.where(or_(*matches.values()))


async def _trip_labels(session: AsyncSession, trips: list[TripRow]) -> dict[str, dict[str, Any]]:
    """Per trip: its call IDs, the riders' public IDs and the vehicle/operator/driver names."""
    trip_ids = [trip.id for trip in trips]
    riders = (
        await session.execute(
            select(TripCallRow.trip_id, TripCallRow.call_id, PassengerRow.public_id)
            .join(CallRow, CallRow.id == TripCallRow.call_id)
            .join(PassengerRow, PassengerRow.id == CallRow.passenger_id)
            .where(TripCallRow.trip_id.in_(trip_ids))
        )
    ).all()
    vehicles = await _names(session, VehicleRow.display_name, {t.vehicle_id for t in trips})
    operators = await _names(session, OperatorRow.name, {t.operator_id for t in trips})
    drivers = await _names(session, DriverRow.name, {t.driver_id for t in trips if t.driver_id})
    labels: dict[str, dict[str, Any]] = {
        trip.id: {
            "call_ids": [],
            "passenger_ids": [],
            "vehicle_name": vehicles.get(trip.vehicle_id),
            "operator_name": operators.get(trip.operator_id),
            "driver_name": drivers.get(trip.driver_id) if trip.driver_id else None,
        }
        for trip in trips
    }
    for trip_id, call_id, public_id in sorted(riders):
        labels[trip_id]["call_ids"].append(call_id)
        if public_id not in labels[trip_id]["passenger_ids"]:
            labels[trip_id]["passenger_ids"].append(public_id)
    for label in labels.values():
        label["passenger_ids"].sort()
    return labels


async def _names(session: AsyncSession, column: Any, ids: set[str]) -> dict[str, str]:
    """{id: name} for the rows of `column`'s table with these IDs."""
    if not ids:
        return {}
    table = column.class_
    rows = (await session.execute(select(table.id, column).where(table.id.in_(ids)))).all()
    return {str(row[0]): str(row[1]) for row in rows}


def _timed_path(trip: Trip) -> list[TimedPoint]:
    """The trip's path points with the time the vehicle passed each one (constant speed)."""
    points = geo.decode_polyline(trip.path) if trip.path else []
    if len(points) < 2:
        return []
    legs = [geo.distance_m(a, b) for a, b in pairwise(points)]
    total = sum(legs) or 1.0
    duration = trip.ended_at - trip.started_at
    timed = [TimedPoint(ts=trip.started_at, lat=points[0].lat, lng=points[0].lng)]
    covered = 0.0
    for point, leg in zip(points[1:], legs, strict=True):
        covered += leg
        timed.append(
            TimedPoint(
                ts=trip.started_at + duration * (covered / total), lat=point.lat, lng=point.lng
            )
        )
    return timed


def _state_key(state: VehicleLiveState) -> dict[str, Any]:
    """What makes a live state different from the previous one (the timestamp does not)."""
    return state.model_dump(exclude={"updated_at"})


def _own_vehicles(scope: RegionScope) -> Select[Any]:
    return select(VehicleRow.id).where(VehicleRow.operator_id == scope.operator_id)


def _filter(statement: Select[Any], column: Any, value: object) -> Select[Any]:
    """Add `column = value` (or IN for a list); nothing when the filter is not set."""
    if value is None or value == "" or value == []:
        return statement
    if isinstance(value, list):
        return statement.where(column.in_(value))
    return statement.where(column == value)


def _search(statement: Select[Any], q: Query, columns: Mapping[str, Any]) -> Select[Any]:
    """Case-insensitive "contains q" in the q_field column, or in any of them."""
    if not q.q:
        return statement
    text = f"%{q.q.strip().lower()}%"
    matches = {name: func.lower(column).like(text) for name, column in columns.items()}
    if q.q_field in matches:
        return statement.where(matches[q.q_field])
    return statement.where(or_(*matches.values()))


def _order(q: Query, columns: Mapping[str, Any]) -> list[Any]:
    """ORDER BY terms for the query's sort specs (fields not in `columns` are ignored)."""
    order: list[Any] = []
    for spec in q.sort:
        column = columns.get(spec.field)
        if column is not None:
            order.append(column.desc() if spec.direction == SortDirection.DESC else column)
    return order


def _period(statement: Select[Any], column: Any, q: Query) -> Select[Any]:
    if q.period_start is not None:
        statement = statement.where(column >= q.period_start)
    if q.period_end is not None:
        statement = statement.where(column < q.period_end)
    return statement


async def _fetch(session: AsyncSession, statement: Select[Any], q: Query) -> tuple[list[Any], int]:
    """One page of rows for `statement`, and how many rows there are in total."""
    total = await session.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    rows = (await session.scalars(statement.offset(q.offset).limit(q.page_size))).all()
    return list(rows), total or 0


async def _page[ItemT](
    session: AsyncSession, statement: Select[Any], q: Query, convert: Callable[[Any], ItemT]
) -> Page[ItemT]:
    rows, total = await _fetch(session, statement, q)
    return Page[ItemT](
        items=[convert(row) for row in rows], total=total, page=q.page, page_size=q.page_size
    )
