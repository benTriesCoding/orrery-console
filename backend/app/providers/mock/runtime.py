"""The simulator running inside the API process (FR-SIM-01, FR-SIM-08, D-005, D-024).

MockProvider.start() creates a SimulationRuntime; close() stops it. The runtime
- builds one simulation engine per active region from the database (world_loader.py);
- every second (wall clock), advances each engine to the clock's simulated "now"
  (SIM_SPEED times faster than real time, see simulator/clock.py);
- saves every change in one transaction per region: new and changed calls, finished
  trips, events, riders' inquiries and the latest vehicle positions (FR-SIM-08);
- then hands the same changes, as API schemas, to its listeners (the live event bus,
  Phase 4.10).

First start (FR-SIM-02): a region without any calls yet gets SIM_BACKFILL_DAYS of
history. Its simulation starts that many days ago at local midnight and is run up to
now in fast-forward, in a worker thread after the app has started (start-up stays
instant); the history is saved in one transaction (all or nothing, so an interrupted
backfill simply runs again next time), and the same simulation then continues live.

A later start begins a fresh simulation at the current time. Calls that were still
open when the previous run stopped are closed as cancelled by the system
(reason "simulator_restart"), so the dashboard never shows stuck calls.

Fleet changes (FR-FLEET-04): after a vehicle is created, edited or changes status,
MockProvider calls request_vehicle_sync(). At the next tick the runtime re-reads that
vehicle: an active one joins the simulation (or gets the edit), any other status takes
it out (its calls end as cancelled_system "vehicle_withdrawn"). That tick's RegionUpdate
has fleet_changed=True, so live streams send a fresh snapshot.

Operating rules (FR-OPS-15): after an operator's rules are saved, MockProvider calls
update_rules(). At the start of the next tick the region's engine gets them, so every
dispatch decision from then on uses them (new calls and calls still waiting for a
vehicle); calls already assigned keep their limits.

Stops (FR-MAP-07): after a stop is created or edited, MockProvider calls
request_stops_sync(). At the start of the next tick the region's engine gets the region's
stops again, so new calls use new, moved and re-activated stops and none start or end at
inactive ones.

Service suspensions (FR-ADM-02): after one is created or edited, MockProvider calls
request_suspensions_sync(). At the start of the next tick the region's engine gets the
region's suspensions again (Engine.set_suspensions).

Staff calls (FR-CS-02/03): MockProvider registers, estimates and cancels calls through
engine_for(), which hands over a region's engine while no tick (and no backfill) runs, so
the provider's database write and the engine's change happen together.
"""

import asyncio
import contextlib
import logging
import time as wallclock
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.providers.mock.mapping import (
    call_schema,
    call_values,
    event_schema,
    event_values,
    inquiry_values,
    state_schema,
    state_values,
    trip_values,
)
from app.providers.mock.models import (
    CallRow,
    EventRow,
    InquiryRow,
    RegionRow,
    TripCallRow,
    TripRow,
    VehicleLiveStateRow,
    VehicleRow,
)
from app.providers.mock.world_loader import (
    load_stops,
    load_suspensions,
    load_vehicle,
    load_world,
)
from app.schemas.live import VehicleLiveState
from app.schemas.operations import Call, Event
from simulator.clock import SimClock
from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.records import CallRecord, EventRecord, InquiryRecord, TripRecord, VehicleState
from simulator.world import SimRules, World

logger = logging.getLogger("orrery.simulator")

TICK_SECONDS = 1.0
OPEN_STATUSES = ("requested", "assigned", "waiting_pickup", "on_board")
RESTART_REASON = "simulator_restart"


@dataclass
class _Buffer:
    """Collects what one engine reports between two saves (a simulator Sink)."""

    calls: dict[str, CallRecord] = field(default_factory=dict)  # latest version per call
    trips: list[TripRecord] = field(default_factory=list)
    events: list[EventRecord] = field(default_factory=list)
    inquiries: list[InquiryRecord] = field(default_factory=list)

    def call_changed(self, call: CallRecord) -> None:
        self.calls[call.id] = call

    def trip_finished(self, trip: TripRecord) -> None:
        self.trips.append(trip)

    def event(self, event: EventRecord) -> None:
        self.events.append(event)

    def inquiry(self, inquiry: InquiryRecord) -> None:
        self.inquiries.append(inquiry)

    def take(self) -> "_Buffer":
        taken = _Buffer(self.calls, self.trips, self.events, self.inquiries)
        self.calls, self.trips, self.events, self.inquiries = {}, [], [], []
        return taken


@dataclass(frozen=True)
class RegionUpdate:
    """What changed in one region during one tick, as API schemas."""

    region_id: str
    ts: datetime
    calls: Sequence[Call]
    events: Sequence[Event]
    states: Sequence[VehicleLiveState]
    fleet_changed: bool = False  # a vehicle joined or left: send a fresh snapshot


Listener = Callable[[RegionUpdate], None]


@dataclass
class _RegionSim:
    world: World
    engine: Engine
    buffer: _Buffer


class SimulationRuntime:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        seed: int,
        speed: float,
        start: datetime | None = None,
        wall: Callable[[], float] = wallclock.monotonic,
        tick_seconds: float = TICK_SECONDS,
        backfill_days: int = 0,
        calls_per_day: float | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._seed = seed
        self._start = start or datetime.now(UTC)
        self.clock = SimClock(self._start, speed=speed, wall=wall)
        self._tick_seconds = tick_seconds
        self._backfill_days = backfill_days
        # Riders' calls per region and weekday (SIM_CALLS_PER_DAY, the app always gives one,
        # D-197); None = each region's own volume from its seed demand.json (D-195), or the
        # simulator's default (150) - runtimes built in tests and the stress check.
        self._calls_per_day = calls_per_day
        self._pending_backfill: list[str] = []  # region IDs whose history is not saved yet
        self.ready = asyncio.Event()  # set once the history is saved and live ticking began
        self._regions: dict[str, _RegionSim] = {}
        self._fleet_changes: dict[str, set[str]] = {}  # region ID -> vehicle IDs to re-read
        self._rules_changes: dict[str, dict[str, SimRules]] = {}  # region -> operator -> rules
        self._stops_changes: set[str] = set()  # region IDs whose stops changed
        self._suspension_changes: set[str] = set()  # region IDs whose suspensions changed
        self._listeners: list[Listener] = []
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------ lifecycle

    async def load(self) -> None:
        """Close calls left open by an earlier run and build an engine per active region."""
        async with self._sessionmaker() as session:
            regions = (
                await session.scalars(
                    select(RegionRow).where(RegionRow.is_active.is_(True)).order_by(RegionRow.code)
                )
            ).all()
            for region in regions:
                today = self._start.astimezone(ZoneInfo(region.timezone)).date()
                world = await load_world(session, region, today)
                if world is None:
                    logger.info("simulator_region_skipped", extra={"region": region.code})
                    continue
                roads = world.roads
                logger.info(
                    "simulator_roads",
                    extra={
                        "region": region.code,
                        "roads": roads.source if roads else "straight lines",
                        "nodes": len(roads.nodes) if roads else 0,
                        "edges": len(roads.edges) if roads else 0,
                    },
                )
                engine_start = self._start
                if self._backfill_days > 0 and not await _has_calls(session, region.id):
                    engine_start = history_start(self._start, self._backfill_days, region.timezone)
                    self._pending_backfill.append(region.id)
                else:
                    await self._close_open_calls(session, region.id)
                buffer = _Buffer()
                demand = self._demand_for(world)
                logger.info(
                    "simulator_demand",
                    extra={
                        "region": region.code,
                        "demand": "personas" if world.demand_profile else "random",
                        "calls_per_weekday": demand.calls_per_day,
                    },
                )
                engine = Engine(
                    world,
                    seed=self._seed,
                    start=engine_start,
                    sink=buffer,
                    demand=demand,
                )
                self._regions[region.id] = _RegionSim(world, engine, buffer)
            await session.commit()
        logger.info("simulator_loaded", extra={"regions": len(self._regions)})

    def _demand_for(self, world: World) -> DemandSettings:
        """The region's demand: SIM_CALLS_PER_DAY if set, else its own weekday volume."""
        if self._calls_per_day is not None:
            return DemandSettings(calls_per_day=self._calls_per_day)
        if world.demand_profile is not None:
            return DemandSettings(calls_per_day=world.demand_profile.weekday)
        return DemandSettings()

    async def start(self) -> None:
        """Load the worlds and start ticking in the background (after any backfill)."""
        await self.load()
        if not self._pending_backfill:
            await self.tick()  # store the first positions right away
            self.ready.set()
        self._task = asyncio.create_task(self._run(), name="simulator")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def add_listener(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def remove_listener(self, listener: Listener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    @property
    def region_ids(self) -> list[str]:
        return list(self._regions)

    def request_vehicle_sync(self, region_id: str, vehicle_id: str) -> None:
        """Re-read this vehicle at the next tick (it was created, edited or changed status)."""
        if region_id in self._regions:
            self._fleet_changes.setdefault(region_id, set()).add(vehicle_id)

    def update_rules(self, region_id: str, operator_id: str, rules: SimRules) -> None:
        """Dispatch with these rules for the operator from the next tick on (FR-OPS-15)."""
        if region_id in self._regions:
            self._rules_changes.setdefault(region_id, {})[operator_id] = rules

    def request_stops_sync(self, region_id: str) -> None:
        """Re-read the region's stops at the next tick (one was created or edited)."""
        if region_id in self._regions:
            self._stops_changes.add(region_id)

    def request_suspensions_sync(self, region_id: str) -> None:
        """Re-read the region's suspensions at the next tick (one was created or edited)."""
        if region_id in self._regions:
            self._suspension_changes.add(region_id)

    @contextlib.asynccontextmanager
    async def engine_for(self, region_id: str) -> AsyncIterator[Engine | None]:
        """The region's engine (None: not simulated), while ticks and backfill wait."""
        async with self._lock:
            region = self._regions.get(region_id)
            yield region.engine if region is not None else None

    def rules_for(self, region_id: str, operator_id: str) -> SimRules | None:
        """The rules the region's simulation uses for the operator now (None: not simulated)."""
        region = self._regions.get(region_id)
        return region.engine.rules_for(operator_id) if region is not None else None

    # ------------------------------------------------------------ ticking

    async def backfill(self) -> None:
        """Run each pending region up to the start in fast-forward and save its history."""
        async with self._lock:  # staff calls wait until the history is there (engine_for)
            await self._backfill()

    async def _backfill(self) -> None:
        while self._pending_backfill:
            region_id = self._pending_backfill.pop(0)
            region = self._regions[region_id]
            started = wallclock.perf_counter()
            # The engine is plain Python: run it in a worker thread so the API stays responsive.
            await asyncio.to_thread(region.engine.advance_to, self._start)
            history = region.buffer.take()
            async with self._sessionmaker() as session:
                await self._save_history(session, region_id, history)
                await session.commit()
            logger.info(
                "simulator_backfill_done",
                extra={
                    "days": self._backfill_days,
                    "calls": len(history.calls),
                    "trips": len(history.trips),
                    "events": len(history.events),
                    "seconds": round(wallclock.perf_counter() - started, 1),
                },
            )

    async def _run(self) -> None:
        if not self.ready.is_set():
            try:
                await self.backfill()
                await self.tick()
            except Exception:
                logger.exception("simulator_backfill_failed")
            self.ready.set()
        while True:
            await asyncio.sleep(self._tick_seconds)
            try:
                await self.tick()
            except Exception:  # keep the simulation alive; the next tick tries again
                logger.exception("simulator_tick_failed")

    async def tick(self) -> None:
        """Advance every region to the clock's current time, save the changes, notify."""
        async with self._lock:
            now = self.clock.now()
            for region_id, region in self._regions.items():
                self._apply_rules_changes(region_id, region)
                await self._apply_stops_changes(region_id, region)
                await self._apply_suspension_changes(region_id, region)
                # In a worker thread, like the backfill: at a high speed and volume a tick's
                # simulation can take a few hundred ms, and the API answers meanwhile (D-196).
                await asyncio.to_thread(region.engine.advance_to, now)
                fleet_changed = await self._apply_fleet_changes(region_id, region, now)
                changes = region.buffer.take()
                states = region.engine.vehicle_states()
                async with self._sessionmaker() as session:
                    await self._save(session, region_id, changes, now, states)
                    await session.commit()
                self._notify(
                    RegionUpdate(
                        region_id=region_id,
                        ts=now,
                        calls=[call_schema(c, region_id, now) for c in changes.calls.values()],
                        events=[event_schema(e, region_id) for e in changes.events],
                        states=[state_schema(s, region_id) for s in states],
                        fleet_changed=fleet_changed,
                    )
                )

    async def _apply_fleet_changes(self, region_id: str, region: _RegionSim, now: datetime) -> bool:
        """Add, update or remove the vehicles changed since the last tick (at `now`)."""
        vehicle_ids = self._fleet_changes.pop(region_id, set())
        if not vehicle_ids:
            return False
        today = now.astimezone(ZoneInfo(region.world.timezone)).date()
        async with self._sessionmaker() as session:
            for vehicle_id in sorted(vehicle_ids):
                row = await session.get(VehicleRow, vehicle_id)
                if row is None or row.region_id != region_id or row.status != "active":
                    region.engine.remove_vehicle(vehicle_id)
                else:
                    sim = await load_vehicle(session, row, region.world, today)
                    region.engine.add_or_update_vehicle(sim)
        logger.info("simulator_fleet_changed", extra={"vehicles": len(vehicle_ids)})
        return True

    def _apply_rules_changes(self, region_id: str, region: _RegionSim) -> None:
        """Hand the rules saved since the last tick to the region's engine."""
        changes = self._rules_changes.pop(region_id, {})
        for operator_id, rules in changes.items():
            region.engine.set_rules(operator_id, rules)
        if changes:
            logger.info("simulator_rules_changed", extra={"operators": len(changes)})

    async def _apply_stops_changes(self, region_id: str, region: _RegionSim) -> None:
        """Hand the region's stops to its engine again if they changed since the last tick."""
        if region_id not in self._stops_changes:
            return
        self._stops_changes.discard(region_id)
        async with self._sessionmaker() as session:
            stops = await load_stops(session, region_id)
        if region.engine.set_stops(stops):
            region.world = replace(region.world, stops=stops)
            logger.info("simulator_stops_changed", extra={"stops": len(stops)})
        else:
            logger.warning("simulator_stops_ignored", extra={"reason": "fewer than 2 active"})

    async def _apply_suspension_changes(self, region_id: str, region: _RegionSim) -> None:
        """Hand the region's suspensions to its engine again if they changed."""
        if region_id not in self._suspension_changes:
            return
        self._suspension_changes.discard(region_id)
        async with self._sessionmaker() as session:
            suspensions = await load_suspensions(session, region_id)
        region.engine.set_suspensions(suspensions)
        region.world = replace(region.world, suspensions=suspensions)
        logger.info("simulator_suspensions_changed", extra={"suspensions": len(suspensions)})

    def _notify(self, update: RegionUpdate) -> None:
        for listener in list(self._listeners):
            try:
                listener(update)
            except Exception:
                logger.exception("simulator_listener_failed")

    # ------------------------------------------------------------ saving

    async def _save(
        self,
        session: AsyncSession,
        region_id: str,
        changes: _Buffer,
        now: datetime,
        states: Sequence[VehicleState],
    ) -> None:
        await upsert(
            session, CallRow, [call_values(c, region_id, now) for c in changes.calls.values()]
        )
        if changes.trips:
            await session.execute(
                insert(TripRow), [trip_values(t, region_id) for t in changes.trips]
            )
            links = [
                {"trip_id": trip.id, "call_id": call_id}
                for trip in changes.trips
                for call_id in trip.call_ids
            ]
            if links:
                await session.execute(insert(TripCallRow), links)
        if changes.events:
            await session.execute(
                insert(EventRow), [event_values(e, region_id) for e in changes.events]
            )
        if changes.inquiries:
            await session.execute(
                insert(InquiryRow), [inquiry_values(i, region_id) for i in changes.inquiries]
            )
        await upsert(
            session,
            VehicleLiveStateRow,
            [state_values(s, region_id) for s in states],
            key="vehicle_id",
        )

    async def _save_history(self, session: AsyncSession, region_id: str, history: _Buffer) -> None:
        """Insert a backfill's records (all new) in chunks; the caller commits."""
        last_change = self._start
        await insert_chunks(
            session,
            CallRow,
            [call_values(c, region_id, last_change) for c in history.calls.values()],
        )
        await insert_chunks(session, TripRow, [trip_values(t, region_id) for t in history.trips])
        await insert_chunks(
            session,
            TripCallRow,
            [
                {"trip_id": trip.id, "call_id": call_id}
                for trip in history.trips
                for call_id in trip.call_ids
            ],
        )
        await insert_chunks(session, EventRow, [event_values(e, region_id) for e in history.events])
        await insert_chunks(
            session, InquiryRow, [inquiry_values(i, region_id) for i in history.inquiries]
        )

    async def _close_open_calls(self, session: AsyncSession, region_id: str) -> None:
        result = await session.execute(
            update(CallRow)
            .where(CallRow.region_id == region_id, CallRow.status.in_(OPEN_STATUSES))
            .values(
                status="cancelled_system",
                cancel_reason=RESTART_REASON,
                updated_at=datetime.now(UTC),
            )
        )
        closed = getattr(result, "rowcount", 0) or 0
        if closed:
            logger.info("simulator_closed_open_calls", extra={"count": closed})


async def upsert(
    session: AsyncSession, model: Any, rows: list[dict[str, Any]], *, key: str = "id"
) -> None:
    """Insert new rows and update existing ones, by primary key (portable SQL, NFR-PORT-01)."""
    if not rows:
        return
    column = getattr(model, key)
    ids = [row[key] for row in rows]
    existing = set((await session.scalars(select(column).where(column.in_(ids)))).all())
    new = [row for row in rows if row[key] not in existing]
    changed = [row for row in rows if row[key] in existing]
    if new:
        await session.execute(insert(model), new)
    if changed:
        await session.execute(update(model), changed)


def history_start(start: datetime, days: int, timezone: str) -> datetime:
    """Local midnight `days` days before `start`: where a backfilled history begins."""
    zone = ZoneInfo(timezone)
    first_day = start.astimezone(zone).date() - timedelta(days=days)
    return datetime.combine(first_day, time(0), tzinfo=zone).astimezone(UTC)


async def insert_chunks(
    session: AsyncSession, model: Any, rows: list[dict[str, Any]], size: int = 1000
) -> None:
    """INSERT many rows, a chunk at a time (keeps each statement small)."""
    for first in range(0, len(rows), size):
        await session.execute(insert(model), rows[first : first + size])


async def _has_calls(session: AsyncSession, region_id: str) -> bool:
    return (
        await session.scalar(select(CallRow.id).where(CallRow.region_id == region_id).limit(1))
    ) is not None
