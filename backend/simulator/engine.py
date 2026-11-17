"""The simulation engine (FR-SIM-03..07): calls arrive, vehicles drive, riders board and alight.

It is a discrete-event simulation. Everything that will happen is an entry in a
queue ordered by time: "the next call arrives at 08:03:12", "DJ02 reaches DJ17 at
08:05:40", "this rider gives up at 08:06:00"... advance_to(t) handles every entry up
to t in order; handling one entry may add new ones. Between entries nothing changes,
except that a driving vehicle's position is interpolated along its leg (FR-SIM-05): along
the road path when the region has roads (roads.py, D-191), else a straight line. Results
depend only on the world, the seed and the start time, never on how often advance_to is
called: that is the determinism FR-SIM-01 asks for.

A call's life:
  requested -> assigned (a vehicle accepted it, 4.4)
            -> waiting_pickup (the vehicle is driving to the pickup)
            -> on_board -> completed
  or cancelled_rider (the rider declined the pickup window, or gave up before pickup),
  cancelled_system (no room for a reservation at its time, no vehicle could take it
  within 30 minutes, or the system rejected it), no_show (the rider never came; the
  vehicle waits two minutes).

Vehicles follow their schedule (4.3), but a vehicle never stops mid-route: if its
service period ends while it still has riders or pickups, it stays in service until
the route is done, then switches.

The fleet can change while the simulation runs (FR-FLEET-04): add_or_update_vehicle()
brings a new or re-activated vehicle in (or applies an edit), remove_vehicle() takes one
out; the calls it was carrying or about to pick up end as cancelled by the system.

Operating rules can change too (FR-OPS-15): set_rules() gives an operator new limits for
every dispatch decision from now on, i.e. new calls and calls still waiting for a vehicle
(retried every minute). Calls already assigned keep the limits they were accepted with.

Service suspensions (FR-ADM-02, suspensions.py) pause service at stops, service areas,
vehicles or the whole region for a while: no new call starts or ends at a suspended stop
(riders cannot book one) and a suspended vehicle takes no new calls of the suspended booking
type. set_suspensions() replaces them while the simulation runs.

Booking (D-194): when an on-demand call first gets a vehicle, the rider is offered a pickup
window, from the minute of the planned pickup and ten minutes long (quote_window()). A
rider whose wait until the window starts would be longer than their patience (drawn per
call, from its own random stream) declines, and the call ends as cancelled_rider
(quote_declined); otherwise the window is a promise that dispatch and re-planning keep:
the pickup is planned within it, and the vehicle waits for its start. A reservation's
window starts at its reserved time. A reservation is booked only if, at its time, vehicles
will be in service for it and the reservations already booked in that half hour leave
seats (reservation_open()); otherwise it ends at once as cancelled_system
(reservation_full).

Staff at the console (FR-CS-02/03) register calls with submit(plan, call_id) (the call keeps
the ID the console gave it), ask estimate() what dispatch would do with a call right now
without changing anything, and cancel open calls on a rider's behalf with cancel().

Riders also send a few inquiries a day (FR-CS-04, inquiries.py) when the world names their
language; they come from their own random stream, so calls and trips stay the same.
"""

import heapq
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

from simulator.demand import CallPlan, DemandSettings, demand_for
from simulator.dispatch import (
    DWELL_S,
    QUOTE_WINDOW_S,
    Assignment,
    CallLimits,
    NewCall,
    Planner,
    RouteStop,
    StopAction,
    VehicleSnapshot,
    quote_window,
    without,
)
from simulator.geo import LatLng, bearing_deg, distance_m, encode_polyline, interpolate, kmh_to_mps
from simulator.inquiries import InquiryModel, RecentRide
from simulator.kinds import BookingType, CallChannel, CallStatus, EventType, LiveStatus, Outcome
from simulator.records import (
    CallRecord,
    EventParam,
    EventRecord,
    InquiryRecord,
    Sink,
    TripRecord,
    VehicleState,
)
from simulator.rng import IdFactory, RandomStreams
from simulator.schedule import VehicleSchedule
from simulator.suspensions import SimSuspension, Suspensions
from simulator.world import SimRules, SimStop, SimVehicle, World

SPEED_RANGE_KMH = (20.0, 35.0)  # FR-SIM-05, straight lines (no roads)
ROAD_TIME_FACTOR = (0.85, 1.2)  # on roads: the planned time times a random factor per leg
NO_SHOW_WAIT_S = 120  # how long a vehicle waits for a rider who does not come
RETRY_S = 60  # an unassigned call is offered to the vehicles again after this
GIVE_UP_S = 30 * 60  # ...until this long after its requested (or reserved) time
RESERVATION_DISPATCH_LEAD_S = 20 * 60  # reservations are dispatched this long before
# Re-planning and rebalancing (D-193)
REPLAN_S = 60  # every minute, assigned calls not yet driven to are placed again...
REPLAN_MIN_GAIN_S = 60  # ...and move when that saves at least this much score
REBALANCE_S = 600  # every 10 minutes, idle vehicles may move towards expected demand...
REBALANCE_IDLE_S = 300  # ...when they have been idle this long...
REBALANCE_MAX_DRIVE_S = 600  # ...to a stop at most this far...
REBALANCE_MIN_GAIN_S = 30  # ...if it brings a random call this much closer to a vehicle
REBALANCE_CANDIDATES = 8  # stops tried per vehicle: those least covered by the others
REBALANCE_BEFORE_CHANGE_S = 900  # not when the vehicle's schedule changes within this
RESERVATION_SLOT_S = 1800  # reservations are counted per half hour of their time...
RESERVATION_SEAT_SHARE = 0.5  # ...and may take at most this share of the seats in service
CANCEL_BY_RIDER = "rider_cancelled"
CANCEL_QUOTE_DECLINED = "quote_declined"  # the rider did not accept the pickup window
CANCEL_RESERVATION_FULL = "reservation_full"  # no room for a reservation at its time
CANCEL_NO_VEHICLE = "no_vehicle_available"
CANCEL_VEHICLE_WITHDRAWN = "vehicle_withdrawn"
BY_STAFF = "staff"  # who cancelled, in call_cancelled events: rider, system or staff

_OPEN = frozenset({CallStatus.REQUESTED, CallStatus.ASSIGNED, CallStatus.WAITING_PICKUP})
_WAITING = frozenset({CallStatus.ASSIGNED, CallStatus.WAITING_PICKUP})

# Kinds of queue entries
_ARRIVAL = "arrival"  # the demand model's next call
_CREATE = "create"  # a call submitted from outside (submit())
_DISPATCH = "dispatch"
_RIDER_CANCEL = "rider_cancel"
_STATUS = "status"  # a vehicle's schedule changes
_REACH = "reach"  # a vehicle reaches the end of its leg
_DEPART = "depart"  # a vehicle's dwell at a stop is over
_BOARD = "board"
_NO_SHOW = "no_show"
_INQUIRY = "inquiry"  # a rider sends a question
_REPLAN = "replan"  # assigned calls are placed again
_REBALANCE = "rebalance"  # idle vehicles move towards expected demand

MAX_FAILED_TOURS = 5000  # outings remembered for their way back (a few days' worth)
RECENT_RIDES = 50  # completed rides riders may write about (within a day)


@dataclass(frozen=True)
class _Leg:
    from_stop_id: str
    to_stop_id: str
    start: LatLng
    end: LatLng
    depart_at: datetime
    arrive_at: datetime
    speed_mps: float
    heading_deg: float
    distance_m: float
    call_ids: tuple[str, ...]
    reposition: bool = False  # an empty drive towards expected demand (rebalancing)
    path: tuple[LatLng, ...] = ()  # from start to end; two points for a straight leg
    along_m: tuple[float, ...] = ()  # distance from the start to each point of `path`

    def place(self, fraction: float) -> tuple[LatLng, float]:
        """Where the vehicle is `fraction` (0..1) of the way along the leg, and its heading."""
        if len(self.path) <= 2:  # a straight leg: exactly as before roads
            return interpolate(self.start, self.end, fraction), self.heading_deg
        target = min(1.0, max(0.0, fraction)) * self.along_m[-1]
        piece = min(max(bisect_right(self.along_m, target) - 1, 0), len(self.path) - 2)
        a, b = self.path[piece], self.path[piece + 1]
        span = self.along_m[piece + 1] - self.along_m[piece]
        share = (target - self.along_m[piece]) / span if span > 0 else 1.0
        heading = bearing_deg(a, b) if a != b else self.heading_deg
        return interpolate(a, b, share), heading


@dataclass
class _Vehicle:
    sim: SimVehicle
    schedule: VehicleSchedule
    stop_id: str  # the stop it is at, or the stop its current leg started from
    status: LiveStatus = LiveStatus.OFFLINE  # what the dashboard shows
    scheduled: LiveStatus = LiveStatus.OFFLINE  # what the schedule says right now
    next_change_at: datetime | None = None  # when the schedule changes next
    heading_deg: float = 0.0
    route: list[RouteStop] = field(default_factory=list)
    leg: _Leg | None = None
    busy_until: datetime | None = None  # dwelling at a stop until then
    onboard: dict[str, int] = field(default_factory=dict)  # call ID -> party size
    boarding: dict[str, int] = field(default_factory=dict)  # waiting at the stop to board
    idle_since: datetime | None = None  # parked without work since then (rebalancing)
    reposition_to: str | None = None  # the stop rebalancing sends it to
    token: int = 0  # invalidates superseded "depart" entries
    generation: int = 0  # invalidates "status" and "reach" entries of a removed vehicle

    @property
    def idle(self) -> bool:
        """Parked with nothing to do."""
        return self.leg is None and self.busy_until is None and not self.route


class Engine:
    def __init__(
        self,
        world: World,
        *,
        seed: int,
        start: datetime,
        sink: Sink,
        demand: DemandSettings | None = None,
    ) -> None:
        if start.tzinfo is None:
            raise ValueError("start must be timezone-aware")
        self._world = world
        self._sink = sink
        self._now = start
        streams = RandomStreams(seed)
        self._movement = streams.stream("movement")
        self._patience = streams.stream("patience")  # its own stream: calls stay the same
        # The region is part of the run name: every region's engine starts at the same
        # moment with the same seed, and their calls, trips and events share tables.
        self._ids = IdFactory(seed, f"{world.region_id}:{start.isoformat()}")
        self._demand_settings = demand or DemandSettings()
        self._demand = demand_for(world, streams.stream("demand"), self._demand_settings)
        self._failed_tours: dict[str, None] = {}  # outings whose call out failed (D-195)
        self._planner = Planner(world)
        self._router = self._planner.router  # one cache of paths for planning and driving
        self._stops = world.stops_by_id
        self._passengers = {p.id: p.public_id for p in world.passengers}
        self._rider_ids = tuple(p.id for p in world.passengers)
        self._recent_rides: deque[RecentRide] = deque(maxlen=RECENT_RIDES)
        self._inquiry_model = (
            InquiryModel(
                streams.stream("inquiries"),
                world.inquiry_locale,
                world.timezone,
                self._demand_settings.inquiries_per_day,
            )
            if world.inquiry_locale and self._demand_settings.inquiries_per_day > 0
            else None
        )

        self._queue: list[tuple[datetime, int, str, str, int]] = []
        self._sequence = 0
        self._tokens = 0  # source of unique tokens for queue entries that can go stale
        self._plans: dict[str, CallPlan] = {}  # by call ID (and by submit key before creation)
        self._given_ids: dict[str, str] = {}  # submit key -> the call ID chosen outside
        self._calls: dict[str, CallRecord] = {}  # calls that are not finished yet
        self._limits: dict[str, CallLimits] = {}
        self._rules: dict[str, SimRules] = dict(world.rules)  # by operator ID; set_rules()
        self._suspensions = Suspensions(world.suspensions, world.timezone)

        self._vehicles: dict[str, _Vehicle] = {}
        for sim in world.vehicles:
            vehicle = _Vehicle(
                sim,
                VehicleSchedule(sim.blocks, world.timezone),
                sim.home_stop_id,
                idle_since=start,
            )
            self._vehicles[sim.id] = vehicle
            self._follow_schedule(vehicle, start, announce=False)
        self._push(start + timedelta(seconds=REPLAN_S), _REPLAN, "")
        self._push(start + timedelta(seconds=REBALANCE_S), _REBALANCE, "")
        if self._demand_settings.calls_per_day > 0:
            self._push(self._demand.next_arrival(start), _ARRIVAL, "")
        if self._inquiry_model is not None:
            self._push(self._inquiry_model.next_arrival(start), _INQUIRY, "")

    # ------------------------------------------------------------ public interface

    @property
    def now(self) -> datetime:
        return self._now

    @property
    def demand(self) -> DemandSettings:
        """How many calls riders make, and their mix (read-only)."""
        return self._demand_settings

    def advance_to(self, moment: datetime) -> None:
        """Run the simulation up to `moment` (inclusive)."""
        if moment < self._now:
            raise ValueError("the simulation cannot go back in time")
        while self._queue and self._queue[0][0] <= moment:
            at, _, kind, key, token = heapq.heappop(self._queue)
            self._now = at
            self._handle(kind, key, token, at)
        self._now = moment

    def submit(self, plan: CallPlan, call_id: str | None = None) -> None:
        """Add a call from outside the demand model (tests; calls registered by staff, which
        keep the ID `call_id` the console stored them under)."""
        if plan.requested_at < self._now:
            raise ValueError("a submitted call cannot be in the past")
        key = f"submitted-{self._sequence}"
        self._plans[key] = plan
        if call_id is not None:
            self._given_ids[key] = call_id
        self._push(plan.requested_at, _CREATE, key)

    def estimate(
        self, pickup_stop_id: str, dropoff_stop_id: str, party_size: int
    ) -> Assignment | None:
        """What dispatch would do with an on-demand call made now (FR-CS-02), without changing
        anything: the vehicle and the expected wait, or None if no vehicle could take it."""
        probe = CallRecord(
            id="estimate",
            passenger_id="",
            booking_type=BookingType.ON_DEMAND,
            channel=CallChannel.PHONE,
            requested_at=self._now,
            reserved_for=None,
            pickup_stop_id=pickup_stop_id,
            dropoff_stop_id=dropoff_stop_id,
            party_size=party_size,
            status=CallStatus.REQUESTED,
        )
        found = self._find_vehicle(probe, self._now)
        return found[0] if found else None

    def reservation_open(self, reserved_for: datetime, party_size: int) -> bool:
        """Can a reservation for this time be booked now (D-194)? Some vehicle that seats the
        party will be in service then (and not paused for reservations), and the riders of
        the reservations already booked in that half hour, with this party, take at most
        RESERVATION_SEAT_SHARE of the seats in service."""
        vehicles = [
            v
            for v in self._vehicles.values()
            if v.schedule.status_at(reserved_for) == LiveStatus.IN_SERVICE
            and not self._suspensions.vehicle_suspended(
                v.sim.id, BookingType.RESERVATION, reserved_for
            )
        ]
        if not any(v.sim.capacity >= party_size for v in vehicles):
            return False
        slot = int(reserved_for.timestamp()) // RESERVATION_SLOT_S
        booked = sum(
            c.party_size
            for c in self._calls.values()
            if c.reserved_for is not None
            and c.status in _OPEN
            and int(c.reserved_for.timestamp()) // RESERVATION_SLOT_S == slot
        )
        seats = sum(v.sim.capacity for v in vehicles)
        return booked + party_size <= RESERVATION_SEAT_SHARE * seats

    def cancel(self, call_id: str, reason: str) -> CallRecord | None:
        """Cancel a call on the rider's behalf (FR-CS-03) while it is requested, assigned or
        its vehicle is on the way, never once the rider is on board. The call ends as
        cancelled_rider with `reason`; returns it, or None if it cannot be cancelled now."""
        pending = next((key for key, given in self._given_ids.items() if given == call_id), None)
        if pending is not None:  # submitted since the last advance: create it now, then cancel
            self._create(self._plans.pop(pending), self._now, self._given_ids.pop(pending))
        call = self._calls.get(call_id)
        if call is None or call.status not in _OPEN:
            return None
        return self._cancel(call, self._now, CallStatus.CANCELLED_RIDER, reason, by=BY_STAFF)

    def active_calls(self) -> list[CallRecord]:
        """Calls not yet completed, cancelled or no-show, oldest first."""
        return sorted(self._calls.values(), key=lambda call: (call.requested_at, call.id))

    def vehicle_states(self) -> list[VehicleState]:
        """Where every vehicle is right now and what it is doing (world order)."""
        return [self._state(vehicle) for vehicle in self._vehicles.values()]

    def planned_path(self, vehicle_id: str) -> tuple[tuple[str, ...], tuple[LatLng, ...]] | None:
        """The way the vehicle will drive from where it is now through its planned stops
        (the dashboard's Routes layer): the rest of its current leg, then the road path (or
        straight line) between each pair of planned stops, with the planned stops it was made
        for. Only its position when it has nothing planned; None for a vehicle the simulation
        does not know."""
        vehicle = self._vehicles.get(vehicle_id)
        if vehicle is None:
            return None
        state = self._state(vehicle)
        points: list[LatLng] = [state.position]
        stop_id = vehicle.stop_id
        leg = vehicle.leg
        if leg is not None:
            span = (leg.arrive_at - leg.depart_at).total_seconds()
            done = (self._now - leg.depart_at).total_seconds()
            target = min(1.0, max(0.0, done / span if span > 0 else 1.0)) * (
                leg.along_m[-1] if leg.along_m else 0.0
            )
            points += [p for p, a in zip(leg.path, leg.along_m, strict=True) if a > target]
            if not leg.path:
                points.append(leg.end)
            stop_id = leg.to_stop_id
        for next_id in state.planned_stop_ids:
            if next_id == stop_id:
                continue
            start, end = self._stops[stop_id].position, self._stops[next_id].position
            points += self._router.leg(start, end).path[1:]
            stop_id = next_id
        return state.planned_stop_ids, tuple(points)

    @property
    def vehicle_ids(self) -> list[str]:
        return list(self._vehicles)

    def add_or_update_vehicle(self, sim: SimVehicle) -> bool:
        """Bring a vehicle into service now, or apply an edit to one already running.

        A new vehicle starts parked at sim.home_stop_id and follows its schedule from now.
        An edit changes name, capacity, operator and driver; position and route stay.
        Returns True if the vehicle was new.
        """
        current = self._vehicles.get(sim.id)
        if current is not None:
            current.sim = replace(sim, home_stop_id=current.sim.home_stop_id)
            return False
        self._tokens += 1
        vehicle = _Vehicle(
            sim,
            VehicleSchedule(sim.blocks, self._world.timezone),
            sim.home_stop_id,
            generation=self._tokens,
        )
        self._vehicles[sim.id] = vehicle
        self._follow_schedule(vehicle, self._now, announce=False)
        return True

    def set_stops(self, stops: tuple[SimStop, ...]) -> bool:
        """Use these stops from now on (FR-MAP-07: stops added, moved, renamed or switched
        on and off in the console). New calls start and end only at active stops of the
        right call type; a vehicle drives to a moved stop's new place from its next leg.
        Calls already made keep their stops. Stops are never removed, so every stop ID the
        simulation knows stays valid. Returns False, keeping the old stops, if fewer than two
        stops would be active."""
        world = replace(self._world, stops=stops)
        if len(world.active_stops) < 2:
            return False
        self._world = world
        self._stops = world.stops_by_id
        self._demand.use_world(world)
        self._planner.use_world(world)
        return True

    def set_suspensions(self, suspensions: tuple[SimSuspension, ...]) -> None:
        """Respect these suspensions from now on (FR-ADM-02); calls already made keep going."""
        self._suspensions = Suspensions(suspensions, self._world.timezone)

    def stop_suspension(
        self, stop_id: str, booking_type: BookingType, at: datetime
    ) -> SimSuspension | None:
        """The suspension that closes this stop for this booking type at `at`, if any."""
        stop = self._stops.get(stop_id)
        area_id = stop.area_id if stop is not None else None
        return self._suspensions.stop_suspension(stop_id, area_id, booking_type, at)

    def rules_for(self, operator_id: str) -> SimRules:
        """The operating rules dispatch uses for this operator now (the defaults if unset)."""
        return self._rules.get(operator_id, SimRules())

    def set_rules(self, operator_id: str, rules: SimRules) -> None:
        """Use these rules for the operator's dispatch decisions from now on (FR-OPS-15)."""
        self._rules[operator_id] = rules

    def remove_vehicle(self, vehicle_id: str, reason: str = CANCEL_VEHICLE_WITHDRAWN) -> bool:
        """Take a vehicle out of the simulation now (e.g. deactivated or in maintenance).

        Calls it was assigned to or carrying end as cancelled_system with `reason`; a leg
        it was driving is not recorded as a trip. Returns False if it was not running.
        """
        vehicle = self._vehicles.pop(vehicle_id, None)
        if vehicle is None:
            return False
        at = self._now
        for call in list(self._calls.values()):
            if call.vehicle_id == vehicle_id and call.status in _WAITING | {CallStatus.ON_BOARD}:
                self._finish(
                    replace(call, status=CallStatus.CANCELLED_SYSTEM, cancel_reason=reason)
                )
                self._event(
                    at,
                    EventType.CALL_CANCELLED,
                    call=call,
                    vehicle=vehicle,
                    stop_id=call.pickup_stop_id,
                    params={"by": "system", "reason": reason},
                )
        return True

    # ------------------------------------------------------------ queue

    def _push(self, at: datetime, kind: str, key: str, token: int = 0) -> None:
        self._sequence += 1
        heapq.heappush(self._queue, (at, self._sequence, kind, key, token))

    def _handle(self, kind: str, key: str, token: int, at: datetime) -> None:
        if kind == _ARRIVAL:
            planned = self._demand.plan_call(at)
            if planned is not None and not (
                planned.returning and planned.tour in self._failed_tours
            ):
                arrival = self._with_patience(planned)
                if not self._suspended(arrival, at):  # riders cannot book a suspended stop
                    self._create(arrival, at)
            self._push(self._demand.next_arrival(at), _ARRIVAL, "")
        elif kind == _CREATE:
            plan = self._plans.pop(key, None)
            if plan is not None:  # None: already created early by cancel()
                self._create(plan, at, self._given_ids.pop(key, None))
        elif kind == _DISPATCH:
            self._dispatch(key, at)
        elif kind == _RIDER_CANCEL:
            self._rider_cancels(key, at)
        elif kind == _STATUS:
            vehicle = self._vehicles.get(key)
            if vehicle is not None and token == vehicle.generation:
                self._follow_schedule(vehicle, at, announce=True)
        elif kind == _REACH:
            vehicle = self._vehicles.get(key)
            if vehicle is not None and token == vehicle.generation:
                self._reach(vehicle, at)
        elif kind == _DEPART:
            vehicle = self._vehicles.get(key)
            if vehicle is not None and token == vehicle.token:
                vehicle.busy_until = None
                self._start_next(vehicle, at)
        elif kind == _BOARD:
            self._board(key, at)
        elif kind == _NO_SHOW:
            self._no_show(key, at)
        elif kind == _INQUIRY:
            self._inquire(at)
        elif kind == _REPLAN:
            self._replan(at)
            self._push(at + timedelta(seconds=REPLAN_S), _REPLAN, "")
        elif kind == _REBALANCE:
            self._rebalance(at)
            self._push(at + timedelta(seconds=REBALANCE_S), _REBALANCE, "")

    # ------------------------------------------------------------ calls

    def _create(self, plan: CallPlan, at: datetime, call_id: str | None = None) -> None:
        # A rider registered by staff after the world was built is new to the simulation.
        self._passengers.setdefault(plan.passenger_id, plan.passenger_public_id)
        booked = plan.reserved_for is None or self.reservation_open(
            plan.reserved_for, plan.party_size
        )
        window = (
            (plan.reserved_for, plan.reserved_for + timedelta(seconds=QUOTE_WINDOW_S))
            if plan.reserved_for is not None and booked
            else (None, None)
        )
        call = CallRecord(
            id=call_id or self._ids.new("call"),
            passenger_id=plan.passenger_id,
            booking_type=plan.booking_type,
            channel=plan.channel,
            requested_at=at,
            reserved_for=plan.reserved_for,
            pickup_stop_id=plan.pickup_stop_id,
            dropoff_stop_id=plan.dropoff_stop_id,
            party_size=plan.party_size,
            status=CallStatus.REQUESTED,
            pickup_window_from=window[0],
            pickup_window_until=window[1],
        )
        self._plans[call.id] = plan
        self._save(call)
        self._event(
            at,
            EventType.CALL_CREATED,
            call=call,
            stop_id=call.pickup_stop_id,
            params={
                "booking_type": call.booking_type.value,
                "party_size": call.party_size,
                "pickup_stop": self._code(call.pickup_stop_id),
                "dropoff_stop": self._code(call.dropoff_stop_id),
            },
        )
        if not booked:  # no room at that time: the booking is refused at once
            self._cancel(call, at, CallStatus.CANCELLED_SYSTEM, CANCEL_RESERVATION_FULL)
            return
        if plan.rider_cancel_after_s is not None:
            self._push(at + timedelta(seconds=plan.rider_cancel_after_s), _RIDER_CANCEL, call.id)
        dispatch_at = at
        if plan.reserved_for is not None:
            lead = timedelta(seconds=RESERVATION_DISPATCH_LEAD_S)
            dispatch_at = max(at, plan.reserved_for - lead)
        self._push(dispatch_at, _DISPATCH, call.id)

    def _with_patience(self, plan: CallPlan) -> CallPlan:
        """An on-demand rider's patience for the quote (D-194), from its own stream."""
        if plan.reserved_for is not None:
            return plan
        low, high = self._demand_settings.quote_patience_min
        return replace(plan, patience_s=60 * self._patience.randint(low, high))

    def _suspended(self, plan: CallPlan, at: datetime) -> bool:
        """Does a suspension close the call's pickup or drop-off at its pickup time?"""
        when = plan.reserved_for or at
        return any(
            self.stop_suspension(stop_id, plan.booking_type, when) is not None
            for stop_id in (plan.pickup_stop_id, plan.dropoff_stop_id)
        )

    def _dispatch(self, call_id: str, at: datetime) -> None:
        call = self._calls.get(call_id)
        if call is None or call.status != CallStatus.REQUESTED:
            return
        plan = self._plans[call_id]
        if plan.outcome == Outcome.SYSTEM_REJECTS:
            self._cancel(call, at, CallStatus.CANCELLED_SYSTEM, CANCEL_NO_VEHICLE)
            return
        found = self._find_vehicle(call, at)
        if found is not None:
            self._assign(call, found[0], at)
            return
        earliest = call.reserved_for or call.requested_at
        if at >= earliest + timedelta(seconds=GIVE_UP_S):
            self._cancel(call, at, CallStatus.CANCELLED_SYSTEM, CANCEL_NO_VEHICLE)
        else:
            self._push(at + timedelta(seconds=RETRY_S), _DISPATCH, call_id)

    def _candidates(self, call: CallRecord) -> list[_Vehicle]:
        """The vehicles that may take this call now: in service, not paused for its type."""
        pickup_at = call.reserved_for or self._now
        return [
            v
            for v in self._vehicles.values()
            if v.status == LiveStatus.IN_SERVICE
            and v.scheduled == LiveStatus.IN_SERVICE
            and not self._suspensions.vehicle_suspended(v.sim.id, call.booking_type, pickup_at)
        ]

    def _request(self, call: CallRecord, vehicle: _Vehicle) -> NewCall:
        rules = self.rules_for(vehicle.sim.operator_id)
        return NewCall(
            call_id=call.id,
            pickup_stop_id=call.pickup_stop_id,
            dropoff_stop_id=call.dropoff_stop_id,
            party_size=call.party_size,
            earliest_pickup=call.reserved_for or call.requested_at,
            max_wait_s=rules.max_wait_s,
            max_detour_pct=rules.max_detour_pct,
            pickup_window=(
                (call.pickup_window_from, call.pickup_window_until)
                if call.pickup_window_from is not None and call.pickup_window_until is not None
                else None
            ),
        )

    def _find_vehicle(
        self,
        call: CallRecord,
        at: datetime,
        routes: dict[str, VehicleSnapshot] | None = None,
        bound: float | None = None,
    ) -> tuple[Assignment, float] | None:
        """Cheapest insertion (D-193) over the vehicles in service, each with its operator's
        rules: the lowest score (added vehicle time plus the weighted wait), then the earlier
        pickup, then the vehicle's place in the fleet. `routes` replaces some vehicles'
        snapshots (re-planning takes the call out of its own vehicle's route first). With a
        `bound`, only insertions scoring at most that count."""
        best: tuple[float, datetime, int, Assignment] | None = None
        for order, vehicle in enumerate(self._candidates(call)):
            snapshot = (routes or {}).get(vehicle.sim.id) or self._snapshot(vehicle, at)
            request = self._request(call, vehicle)
            limit = best[0] if best is not None else bound
            found = self._planner.best_insertion(snapshot, request, self._limits, limit)
            if found is None:
                continue
            assignment, score = found
            key = (score, assignment.pickup_eta, order)
            if best is None or key < best[:3]:
                best = (*key, assignment)
        return (best[3], best[0]) if best else None

    def _assign(self, call: CallRecord, assignment: Assignment, at: datetime) -> None:
        limits = assignment.limits
        if call.pickup_window_from is None:  # an on-demand call's first vehicle: the quote
            start, until = quote_window(assignment.pickup_eta)
            call = replace(
                call,
                pickup_window_from=start,
                pickup_window_until=until,
                est_wait_s=assignment.est_wait_s,
            )
            wait_s = (start - call.requested_at).total_seconds()
            patience = self._plans[call.id].patience_s
            if patience is not None and wait_s > patience:
                self._cancel(
                    call,
                    at,
                    CallStatus.CANCELLED_RIDER,
                    CANCEL_QUOTE_DECLINED,
                    params={"est_wait_s": max(0, round(wait_s))},
                )
                return
            limits = replace(
                limits,
                earliest_pickup=max(limits.earliest_pickup, start),
                pickup_deadline=min(limits.pickup_deadline, until),
            )
        vehicle = self._vehicles[assignment.vehicle_id]
        vehicle.route = list(assignment.route)
        vehicle.idle_since = None
        self._limits[call.id] = limits
        call = self._save(
            replace(
                call,
                status=CallStatus.ASSIGNED,
                vehicle_id=vehicle.sim.id,
                est_wait_s=assignment.est_wait_s,
            )
        )
        self._event(
            at,
            EventType.DISPATCH_ASSIGNED,
            call=call,
            vehicle=vehicle,
            stop_id=call.pickup_stop_id,
            params={"est_wait_s": assignment.est_wait_s},
        )
        plan = self._plans[call.id]
        if plan.outcome == Outcome.RIDER_CANCELS and call.reserved_for is None:
            # A rider who will give up does so before the vehicle arrives (FR-SIM-06):
            # at the latest 70% of the way to the pickup.
            before_pickup = 0.7 * (assignment.pickup_eta - at).total_seconds()
            self._push(at + timedelta(seconds=max(5.0, before_pickup)), _RIDER_CANCEL, call.id)
        if vehicle.leg is None and vehicle.busy_until is None:
            self._start_next(vehicle, at)

    def _rider_cancels(self, call_id: str, at: datetime) -> None:
        call = self._calls.get(call_id)
        if call is not None and call.status in _OPEN:
            self._cancel(call, at, CallStatus.CANCELLED_RIDER, CANCEL_BY_RIDER)

    def _cancel(
        self,
        call: CallRecord,
        at: datetime,
        status: CallStatus,
        reason: str,
        by: str | None = None,
        params: dict[str, EventParam] | None = None,
    ) -> CallRecord:
        vehicle = self._vehicles.get(call.vehicle_id) if call.vehicle_id else None
        if vehicle is not None:
            vehicle.route = [visit for visit in vehicle.route if visit.call_id != call.id]
            vehicle.boarding.pop(call.id, None)
        cancelled = self._finish(replace(call, status=status, cancel_reason=reason))
        if by is None:
            by = "rider" if status == CallStatus.CANCELLED_RIDER else "system"
        self._event(
            at,
            EventType.CALL_CANCELLED,
            call=call,
            vehicle=vehicle,
            stop_id=call.pickup_stop_id,
            params={"by": by, "reason": reason, **(params or {})},
        )
        if vehicle is not None and vehicle.idle:
            self._follow_schedule(vehicle, at, announce=True, reschedule=False)
        return cancelled

    def _board(self, call_id: str, at: datetime) -> None:
        call = self._calls.get(call_id)
        if call is None or call.status not in _WAITING or call.vehicle_id is None:
            return
        vehicle = self._vehicles[call.vehicle_id]
        vehicle.boarding.pop(call_id, None)
        vehicle.onboard[call_id] = call.party_size
        self._limits[call_id] = replace(self._limits[call_id], picked_up_at=at)
        call = self._save(replace(call, status=CallStatus.ON_BOARD, picked_up_at=at))
        self._event(
            at,
            EventType.PASSENGER_BOARDED,
            call=call,
            vehicle=vehicle,
            stop_id=call.pickup_stop_id,
            params={"party_size": call.party_size, "stop": self._code(call.pickup_stop_id)},
        )

    def _alight(self, vehicle: _Vehicle, call_id: str, at: datetime) -> None:
        call = self._calls.get(call_id)
        vehicle.onboard.pop(call_id, None)
        if call is None:
            return
        call = self._finish(replace(call, status=CallStatus.COMPLETED, dropped_off_at=at))
        self._recent_rides.append(
            RecentRide(call.passenger_id, vehicle.sim.name, self._code(call.dropoff_stop_id), at)
        )
        self._event(
            at,
            EventType.PASSENGER_ALIGHTED,
            call=call,
            vehicle=vehicle,
            stop_id=call.dropoff_stop_id,
            params={"party_size": call.party_size, "stop": self._code(call.dropoff_stop_id)},
        )

    def _inquire(self, at: datetime) -> None:
        """A rider sends a question, about a ride of the last day if it is about a ride."""
        model = self._inquiry_model
        if model is None:
            return
        since = at - timedelta(days=1)
        rides = [ride for ride in self._recent_rides if ride.dropped_off_at >= since]
        draft = model.write(rides, self._rider_ids)
        if draft is not None:
            self._sink.inquiry(
                InquiryRecord(
                    id=self._ids.new("inquiry"),
                    passenger_id=draft.passenger_id,
                    type=draft.type,
                    title=draft.title,
                    body=draft.body,
                    created_at=at,
                )
            )
        self._push(model.next_arrival(at), _INQUIRY, "")

    def _no_show(self, call_id: str, at: datetime) -> None:
        call = self._calls.get(call_id)
        if call is None or call.status not in _WAITING:
            return
        vehicle = self._vehicles[call.vehicle_id] if call.vehicle_id else None
        if vehicle is not None:
            vehicle.boarding.pop(call_id, None)
        call = self._finish(replace(call, status=CallStatus.NO_SHOW))
        self._event(
            at,
            EventType.NO_SHOW,
            call=call,
            vehicle=vehicle,
            stop_id=call.pickup_stop_id,
            params={"stop": self._code(call.pickup_stop_id)},
        )

    # ------------------------------------------------------------ vehicles

    def _follow_schedule(
        self, vehicle: _Vehicle, at: datetime, *, announce: bool, reschedule: bool = True
    ) -> None:
        """Apply the schedule's status when the vehicle is free; plan the next check."""
        if reschedule:
            vehicle.scheduled = vehicle.schedule.status_at(at)
            vehicle.next_change_at = vehicle.schedule.next_change(at)
            if vehicle.next_change_at is not None:
                self._push(vehicle.next_change_at, _STATUS, vehicle.sim.id, vehicle.generation)
        free = vehicle.idle and not vehicle.onboard and not vehicle.boarding
        if vehicle.scheduled == vehicle.status or not free:
            return  # a vehicle with work stays in service until its route is done
        previous, vehicle.status = vehicle.status, vehicle.scheduled
        if announce:
            self._event(
                at,
                EventType.VEHICLE_STATUS_CHANGED,
                vehicle=vehicle,
                stop_id=vehicle.stop_id,
                params={"from": previous.value, "to": vehicle.status.value},
            )

    def _snapshot(self, vehicle: _Vehicle, at: datetime) -> VehicleSnapshot:
        """The vehicle as dispatch sees it (4.4): where and when its route starts."""
        leg = vehicle.leg
        if leg is not None:
            stop_id, free_at = leg.to_stop_id, leg.arrive_at
            locked = 0
            while locked < len(vehicle.route) and vehicle.route[locked].stop_id == stop_id:
                locked += 1
        else:
            stop_id, free_at, locked = vehicle.stop_id, vehicle.busy_until or at, 0
        return VehicleSnapshot(
            vehicle_id=vehicle.sim.id,
            capacity=vehicle.sim.capacity,
            position=self._stops[stop_id].position,
            at_stop_id=stop_id,
            free_at=free_at,
            onboard=sum(vehicle.onboard.values()) + sum(vehicle.boarding.values()),
            route=tuple(vehicle.route),
            locked=locked,
            accepts_pickups_until=vehicle.next_change_at,
        )

    def _start_next(self, vehicle: _Vehicle, at: datetime) -> None:
        """Drive to the next stop of the route (or where rebalancing sends it), or rest."""
        reposition = False
        if vehicle.route:
            vehicle.reposition_to = None
            target = vehicle.route[0].stop_id
            if target == vehicle.stop_id:  # the next job is right here
                self._at_stop(vehicle, at)
                return
        elif vehicle.reposition_to not in (None, vehicle.stop_id):
            assert vehicle.reposition_to is not None
            target, reposition = vehicle.reposition_to, True
        else:
            vehicle.reposition_to = None
            if vehicle.idle_since is None:
                vehicle.idle_since = at
            self._follow_schedule(vehicle, at, announce=True, reschedule=False)
            return
        start = self._stops[vehicle.stop_id].position
        end = self._stops[target].position
        draw = self._movement.uniform  # one draw per leg either way, so runs stay comparable
        if self._world.roads is None:  # straight lines, exactly as before roads (D-064)
            speed = kmh_to_mps(draw(*SPEED_RANGE_KMH))
            meters = distance_m(start, end)
            seconds = meters / speed
            path: tuple[LatLng, ...] = (start, end)
        else:
            road = self._router.leg(start, end)
            seconds = road.time_s * draw(*ROAD_TIME_FACTOR)
            meters, path = road.distance_m, road.path
            speed = meters / seconds if seconds > 0 else 0.0
        along = [0.0]
        for a, b in pairwise(path):
            along.append(along[-1] + distance_m(a, b))
        leg = _Leg(
            from_stop_id=vehicle.stop_id,
            to_stop_id=target,
            start=start,
            end=end,
            depart_at=at,
            arrive_at=at + timedelta(seconds=seconds),
            speed_mps=speed,
            heading_deg=bearing_deg(path[0], path[1]) if len(path) > 1 else bearing_deg(start, end),
            distance_m=meters,
            call_ids=tuple(vehicle.onboard),
            reposition=reposition,
            path=path,
            along_m=tuple(along),
        )
        vehicle.leg = leg
        vehicle.heading_deg = leg.heading_deg
        for visit in vehicle.route:
            if visit.stop_id != target:
                break
            call = self._calls.get(visit.call_id)
            if visit.action == StopAction.PICKUP and call and call.status == CallStatus.ASSIGNED:
                self._save(replace(call, status=CallStatus.WAITING_PICKUP))
        self._event(
            at,
            EventType.VEHICLE_DEPARTED,
            vehicle=vehicle,
            stop_id=leg.from_stop_id,
            params={"stop": self._code(leg.from_stop_id), "next_stop": self._code(target)},
        )
        self._push(leg.arrive_at, _REACH, vehicle.sim.id, vehicle.generation)

    def _reach(self, vehicle: _Vehicle, at: datetime) -> None:
        leg = vehicle.leg
        if leg is None:
            return
        self._sink.trip_finished(
            TripRecord(
                id=self._ids.new("trip"),
                vehicle_id=vehicle.sim.id,
                driver_id=vehicle.sim.driver_id,
                operator_id=vehicle.sim.operator_id,
                from_stop_id=leg.from_stop_id,
                to_stop_id=leg.to_stop_id,
                started_at=leg.depart_at,
                ended_at=at,
                distance_m=round(leg.distance_m),
                call_ids=leg.call_ids,
                path=encode_polyline(leg.path or (leg.start, leg.end)),
            )
        )
        if len(leg.path) > 1:
            vehicle.heading_deg = leg.place(1.0)[1]  # parked facing the way it arrived
        vehicle.leg = None
        vehicle.stop_id = leg.to_stop_id
        self._event(
            at,
            EventType.VEHICLE_ARRIVED,
            vehicle=vehicle,
            stop_id=leg.to_stop_id,
            params={"stop": self._code(leg.to_stop_id)},
        )
        if leg.reposition and not any(v.stop_id == vehicle.stop_id for v in vehicle.route[:1]):
            # An empty drive towards demand: nobody boards here, so no dwell. Work given
            # to it on the way starts now; otherwise it waits here.
            vehicle.reposition_to = None
            if not vehicle.route:
                vehicle.idle_since = at
            self._start_next(vehicle, at)
            return
        self._at_stop(vehicle, at)

    # ------------------------------------------------------------ re-planning (D-193)

    def _replan(self, at: datetime) -> None:
        """Place every assigned call that no vehicle is driving to yet again, where it
        scores best (its own vehicle included), and move it when that saves at least
        REPLAN_MIN_GAIN_S. Riders already on their way keep their vehicle. A call that
        changes vehicle gets a new dispatch_assigned event (param "replanned": 1)."""
        waiting = sorted(
            (c for c in self._calls.values() if c.status == CallStatus.ASSIGNED and c.vehicle_id),
            key=lambda c: (c.reserved_for or c.requested_at, c.id),
        )
        for call in waiting:
            vehicle = self._vehicles.get(call.vehicle_id or "")
            limits = self._limits.get(call.id)
            if vehicle is None or limits is None:
                continue
            snapshot = self._snapshot(vehicle, at)
            place = next((n for n, v in enumerate(snapshot.route) if v.call_id == call.id), None)
            if place is None or place < snapshot.locked:
                continue  # committed: the vehicle is already heading for the pickup stop
            current = self._planner.placement_score(snapshot, call.id, self._limits)
            if current is None:
                continue
            rest = replace(snapshot, route=without(snapshot.route, call.id))
            bound = current - REPLAN_MIN_GAIN_S
            found = self._find_vehicle(call, at, routes={vehicle.sim.id: rest}, bound=bound)
            if found is None or found[1] > bound:
                continue
            assignment, _ = found
            vehicle.route = list(rest.route)
            target = self._vehicles[assignment.vehicle_id]
            target.route = list(assignment.route)
            target.idle_since = None
            self._limits[call.id] = limits  # it keeps the limits it was accepted with
            moved = target is not vehicle
            call = self._save(
                replace(call, vehicle_id=target.sim.id, est_wait_s=assignment.est_wait_s)
            )
            if moved:
                self._event(
                    at,
                    EventType.DISPATCH_ASSIGNED,
                    call=call,
                    vehicle=target,
                    stop_id=call.pickup_stop_id,
                    params={"est_wait_s": assignment.est_wait_s, "replanned": 1},
                )
            if target.leg is None and target.busy_until is None:
                self._start_next(target, at)

    def _rebalance(self, at: datetime) -> None:
        """Send vehicles idle for REBALANCE_IDLE_S towards expected demand: to the stop that
        most shortens the expected drive from the nearest vehicle to the next call's pickup
        (stops weighted by the demand model's pickup_weights), if that saves REBALANCE_MIN_GAIN_S
        and the stop is within REBALANCE_MAX_DRIVE_S. The other vehicles count where they
        are going (their route's last stop), so two idle vehicles never chase one gap.
        Nothing moves while no calls are expected (at night, or without riders' demand)."""
        if self._demand_settings.calls_per_day <= 0 or self._demand.rate_per_hour(at) <= 0:
            return
        serving = [
            v
            for v in self._vehicles.values()
            if v.status == LiveStatus.IN_SERVICE and v.scheduled == LiveStatus.IN_SERVICE
        ]
        idle = [
            v
            for v in serving
            if v.idle
            and v.idle_since is not None
            and (at - v.idle_since).total_seconds() >= REBALANCE_IDLE_S
            and (
                v.next_change_at is None
                or (v.next_change_at - at).total_seconds() > REBALANCE_BEFORE_CHANGE_S
            )
        ]
        if not idle:
            return
        weights = self._demand.pickup_weights(at)
        position = {stop_id: self._stops[stop_id].position for stop_id in weights}
        time_s = self._router.time_s

        def anchor(v: _Vehicle) -> str:
            if v.route:
                return v.route[-1].stop_id
            if v.leg is not None:
                return v.leg.to_stop_id
            return v.reposition_to or v.stop_id

        anchors = {v.sim.id: anchor(v) for v in serving}
        for vehicle in idle:
            others = [
                self._stops[a].position for vid, a in anchors.items() if vid != vehicle.sim.id
            ]
            nearest = {
                s: min((time_s(o, p) for o in others), default=float("inf"))
                for s, p in position.items()
            }
            here = self._stops[vehicle.stop_id].position

            def expected(origin: LatLng, nearest: dict[str, float] = nearest) -> float:
                return sum(
                    w * min(nearest[s], time_s(origin, position[s])) for s, w in weights.items()
                )

            current = expected(here)
            gaps = sorted(
                weights,
                key=lambda s: (-weights[s] * min(nearest[s], time_s(here, position[s])), s),
            )[:REBALANCE_CANDIDATES]
            best: tuple[float, str] | None = None
            for stop_id in gaps:
                if stop_id == vehicle.stop_id or time_s(here, position[stop_id]) > (
                    REBALANCE_MAX_DRIVE_S
                ):
                    continue
                value = expected(position[stop_id])
                if best is None or (value, stop_id) < best:
                    best = (value, stop_id)
            if best is None or current - best[0] < REBALANCE_MIN_GAIN_S:
                continue
            vehicle.reposition_to = best[1]
            anchors[vehicle.sim.id] = best[1]
            self._start_next(vehicle, at)

    def _at_stop(self, vehicle: _Vehicle, at: datetime) -> None:
        """Do every job planned at this stop, then dwell until everyone has boarded."""
        here = vehicle.stop_id
        depart_at = at + timedelta(seconds=DWELL_S)
        while vehicle.route and vehicle.route[0].stop_id == here:
            visit = vehicle.route.pop(0)
            if visit.action == StopAction.DROPOFF:
                self._alight(vehicle, visit.call_id, at)
                continue
            call = self._calls.get(visit.call_id)
            if call is None or call.status not in _WAITING:
                continue
            if call.status == CallStatus.ASSIGNED:
                call = self._save(replace(call, status=CallStatus.WAITING_PICKUP))
            # Reservations board on time; a rider with a window is there from its start.
            limits = self._limits.get(call.id)
            board_at = max(at, limits.earliest_pickup if limits else call.reserved_for or at)
            if self._plans[call.id].outcome == Outcome.NO_SHOW:
                vehicle.route = [v for v in vehicle.route if v.call_id != call.id]
                give_up = board_at + timedelta(seconds=NO_SHOW_WAIT_S)
                self._push(give_up, _NO_SHOW, call.id)
                depart_at = max(depart_at, give_up)
            else:
                vehicle.boarding[call.id] = call.party_size
                self._push(board_at, _BOARD, call.id)
                depart_at = max(depart_at, board_at + timedelta(seconds=DWELL_S))
        vehicle.busy_until = depart_at
        self._tokens += 1
        vehicle.token = self._tokens
        self._push(depart_at, _DEPART, vehicle.sim.id, vehicle.token)

    def _state(self, vehicle: _Vehicle) -> VehicleState:
        now = self._now
        leg = vehicle.leg
        planned: list[str] = []
        if leg is not None:
            span = (leg.arrive_at - leg.depart_at).total_seconds()
            done = (now - leg.depart_at).total_seconds()
            position, heading = leg.place(done / span if span > 0 else 1.0)
            speed = leg.speed_mps
            planned.append(leg.to_stop_id)
        else:
            position = self._stops[vehicle.stop_id].position
            heading = vehicle.heading_deg
            speed = 0.0
        for visit in vehicle.route:
            if not planned or planned[-1] != visit.stop_id:
                planned.append(visit.stop_id)
        waiting = sum(
            call.party_size
            for call in self._calls.values()
            if call.vehicle_id == vehicle.sim.id and call.status in _WAITING
        )
        return VehicleState(
            vehicle_id=vehicle.sim.id,
            position=position,
            heading_deg=heading,
            speed_mps=speed,
            status=vehicle.status,
            onboard_count=sum(vehicle.onboard.values()),
            assigned_waiting_count=waiting,
            next_stop_id=planned[0] if planned else None,
            driver_id=vehicle.sim.driver_id,
            planned_stop_ids=tuple(planned),
            updated_at=now,
        )

    # ------------------------------------------------------------ output helpers

    def _save(self, call: CallRecord) -> CallRecord:
        self._calls[call.id] = call
        self._sink.call_changed(call)
        return call

    def _finish(self, call: CallRecord) -> CallRecord:
        """Save a call in a final status and forget it (no more changes will come)."""
        self._calls.pop(call.id, None)
        self._limits.pop(call.id, None)
        plan = self._plans.pop(call.id, None)
        failed = call.status != CallStatus.COMPLETED  # the rider never got there
        if plan is not None and plan.tour and not plan.returning and failed:
            self._failed_tours[plan.tour] = None
            if len(self._failed_tours) > MAX_FAILED_TOURS:
                del self._failed_tours[next(iter(self._failed_tours))]
        self._sink.call_changed(call)
        return call

    def _event(
        self,
        at: datetime,
        kind: EventType,
        *,
        call: CallRecord | None = None,
        vehicle: _Vehicle | None = None,
        stop_id: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> None:
        values: dict[str, EventParam] = {}
        if vehicle is not None:
            values["vehicle"] = vehicle.sim.name
        values.update(params or {})
        passengers = (self._passengers.get(call.passenger_id, call.passenger_id),) if call else ()
        self._sink.event(
            EventRecord(
                id=self._ids.new("event"),
                ts=at,
                type=kind,
                vehicle_id=vehicle.sim.id if vehicle else (call.vehicle_id if call else None),
                stop_id=stop_id,
                call_id=call.id if call else None,
                passenger_ids=passengers,
                params=values,
            )
        )

    def _code(self, stop_id: str) -> str:
        return self._stops[stop_id].code
