"""Cheapest-insertion dispatch (FR-SIM-04, D-193): which vehicle takes a call, in what order.

Each vehicle has a route: the stops it still has to visit, each with one action
(pick up or drop off one call). To place a new call, we try every way of inserting
its pickup and drop-off into every in-service vehicle's route, keep the insertions
that respect the operating rules, and give the call to the one with the lowest score:
the vehicle time the insertion adds, plus WAIT_WEIGHT times the new rider's wait (the
standard online method for dial-a-ride, as in MATSim's DRT module). Waiting for a rider
whose window has not started counts as vehicle time only when it holds up other stops: at
the end of a route the vehicle would be idle anyway (D-194). The wait term
keeps a rider from waiting much longer just to save the fleet a little driving. If no
vehicle can take the call, it waits or is cancelled by the system (the engine decides).

The engine also re-plans: every minute each call that is assigned but not yet being
driven to is taken out of its route and inserted again where it scores best
(placement_score() and without() give the score of where it is now).

Rules checked for every insertion:
- capacity: never more riders on board than seats;
- maximum wait: pickup no later than the requested time (or the reserved time) plus
  max_wait_s;
- the promised window (D-194): once a rider has accepted a pickup window, the pickup is
  not before its start nor after its end;
- maximum detour: each rider's time in the vehicle at most the direct travel time
  x (1 + max_detour_pct / 100), plus one stop's dwell time;
- a new call is never placed before the stops the vehicle is already committed to
  (the stop it is driving to right now), and its pickup must be reached before the
  vehicle's service period ends.

Riders already on a route are protected: an insertion may not push any of them past
their limits. If the real drive was slower than planned and a rider is already past
a limit, the insertion may not make that rider any later than they already are.

Travel times come from the world's router (roads.py, D-191): on a region's roads the
fastest path at the speeds of its road classes; without roads a straight line at a planning
speed (27.5 km/h, the middle of 20-35 km/h). The engine then takes a little more or less
time per leg at random, so real times differ a little.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from simulator.geo import LatLng
from simulator.roads import STRAIGHT_SPEED_KMH, RoadRouter, Router, StraightRouter
from simulator.world import World

PLANNING_SPEED_KMH = STRAIGHT_SPEED_KMH  # without roads
DWELL_S = 45.0  # time spent at a stop for boarding and alighting
WAIT_WEIGHT = 1.0  # seconds of added vehicle time worth one second of a rider's wait
QUOTE_WINDOW_S = 600  # a quoted pickup window is this long (D-194)


class StopAction(StrEnum):
    PICKUP = "pickup"
    DROPOFF = "dropoff"


@dataclass(frozen=True)
class RouteStop:
    """One planned visit: at stop_id, pick up or drop off one call's party."""

    stop_id: str
    call_id: str
    action: StopAction
    party_size: int


@dataclass(frozen=True)
class CallLimits:
    """The operating-rule limits of one call that is (or will be) on a route."""

    earliest_pickup: datetime  # requested_at, or reserved_for for a reservation
    pickup_deadline: datetime  # earliest_pickup + max_wait_s
    max_ride_s: float  # direct travel time x (1 + max detour) + one dwell
    picked_up_at: datetime | None = None  # set once the rider is on board


@dataclass(frozen=True)
class VehicleSnapshot:
    """A vehicle as dispatch sees it: where and when it is next free, and its route.

    position/at_stop_id/free_at: the place and moment from which the route starts
    (the stop it is driving to and its arrival time, or where it is waiting now).
    locked: how many leading route stops are already committed (new stops go after them).
    """

    vehicle_id: str
    capacity: int
    position: LatLng
    at_stop_id: str | None
    free_at: datetime
    onboard: int = 0
    route: tuple[RouteStop, ...] = ()
    locked: int = 0
    accepts_pickups_until: datetime | None = None


@dataclass(frozen=True)
class NewCall:
    call_id: str
    pickup_stop_id: str
    dropoff_stop_id: str
    party_size: int
    earliest_pickup: datetime  # requested_at, or reserved_for
    max_wait_s: int
    max_detour_pct: int
    # The pickup window the rider accepted (D-194): the pickup happens within it.
    pickup_window: tuple[datetime, datetime] | None = None


@dataclass(frozen=True)
class Assignment:
    vehicle_id: str
    route: tuple[RouteStop, ...]
    pickup_eta: datetime
    dropoff_eta: datetime
    est_wait_s: int  # pickup ETA minus the requested (or reserved) time
    limits: CallLimits  # the new call's limits, for later insertions


def quote_window(pickup_eta: datetime) -> tuple[datetime, datetime]:
    """The pickup window a rider is offered for a planned pickup (D-194): from the minute
    of the expected pickup, QUOTE_WINDOW_S long. The planned pickup is inside it, so the
    promise holds at once; later plans keep the pickup inside it."""
    start = pickup_eta.replace(second=0, microsecond=0)
    return start, start + timedelta(seconds=QUOTE_WINDOW_S)


@dataclass
class _Timeline:
    """When each call is picked up and dropped off if the vehicle drives `route`, in
    seconds since the epoch (plain numbers: route timing runs very often, D-193)."""

    pickup_at: dict[str, float] = field(default_factory=dict)
    dropoff_at: dict[str, float] = field(default_factory=dict)
    finish: float = 0.0
    overloaded: bool = False
    after: list[float] = field(default_factory=list)  # the moment after each visit
    # How long the vehicle waits at each pickup for the rider's earliest time.
    held: dict[str, float] = field(default_factory=dict)
    load_before: list[int] = field(default_factory=list)  # riders on board before each visit


@dataclass(frozen=True)
class _Limits:
    """CallLimits in seconds since the epoch."""

    earliest: float
    deadline: float
    max_ride_s: float
    picked_up_at: float | None

    @classmethod
    def of(cls, limits: CallLimits) -> "_Limits":
        picked = limits.picked_up_at
        return cls(
            limits.earliest_pickup.timestamp(),
            limits.pickup_deadline.timestamp(),
            limits.max_ride_s,
            picked.timestamp() if picked is not None else None,
        )


def _at(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def without(route: Sequence[RouteStop], call_id: str) -> tuple[RouteStop, ...]:
    """The route with a call's pickup and drop-off taken out."""
    return tuple(visit for visit in route if visit.call_id != call_id)


class Planner:
    def __init__(
        self,
        world: World,
        speed_kmh: float = PLANNING_SPEED_KMH,
        wait_weight: float = WAIT_WEIGHT,
    ) -> None:
        self.wait_weight = wait_weight
        self._stops = world.stops_by_id
        self._times: dict[tuple[str, str], float] = {}  # stop to stop, asked very often
        self.router: Router = (
            RoadRouter(world.roads) if world.roads is not None else StraightRouter(speed_kmh)
        )

    def use_world(self, world: World) -> None:
        """Plan with this world's stops from now on (stops moved or added). The router keeps
        its paths: they are keyed by stop positions, so a moved stop gets new ones."""
        self._stops = world.stops_by_id
        self._times.clear()

    # ------------------------------------------------------------ travel estimates

    def travel_s(self, start: LatLng, end: LatLng) -> float:
        return self.router.time_s(start, end)

    def direct_s(self, from_stop_id: str, to_stop_id: str) -> float:
        """Travel time between two stops (kept: dispatch asks for the same pairs again)."""
        key = (from_stop_id, to_stop_id)
        found = self._times.get(key)
        if found is None:
            found = self.travel_s(
                self._stops[from_stop_id].position, self._stops[to_stop_id].position
            )
            self._times[key] = found
        return found

    def limits_for(self, call: NewCall) -> CallLimits:
        direct = self.direct_s(call.pickup_stop_id, call.dropoff_stop_id)
        earliest = call.earliest_pickup
        deadline = earliest + timedelta(seconds=call.max_wait_s)
        if call.pickup_window is not None:  # a promise narrows the rules, never widens them
            earliest = max(earliest, call.pickup_window[0])
            deadline = min(deadline, call.pickup_window[1])
        return CallLimits(
            earliest_pickup=earliest,
            pickup_deadline=deadline,
            max_ride_s=direct * (1 + call.max_detour_pct / 100) + DWELL_S,
        )

    # ------------------------------------------------------------ dispatch

    def assign(
        self,
        vehicles: Sequence[VehicleSnapshot],
        call: NewCall,
        limits: Mapping[str, CallLimits],
    ) -> Assignment | None:
        """The best vehicle for `call`, or None if no vehicle can take it within the rules.

        `vehicles` are the candidates (in service, in a stable order); `limits` holds the
        limits of every call already on their routes. The lowest score wins (added vehicle
        time plus the weighted wait); ties go to the earlier pickup, then the earlier vehicle.
        """
        best: tuple[float, datetime, int, Assignment] | None = None
        for order, vehicle in enumerate(vehicles):
            found = self.best_insertion(vehicle, call, limits)
            if found is None:
                continue
            assignment, score = found
            key = (score, assignment.pickup_eta, order)
            if best is None or key < best[:3]:
                best = (*key, assignment)
        return best[3] if best else None

    def score(self, added_s: float, wait_s: float) -> float:
        """What an insertion costs: the vehicle time it adds plus the weighted wait."""
        return added_s + self.wait_weight * max(0.0, wait_s)

    def placement_score(
        self, vehicle: VehicleSnapshot, call_id: str, limits: Mapping[str, CallLimits]
    ) -> float | None:
        """The score of a call where it is now on this vehicle's route (None: not on it)."""
        if not any(visit.call_id == call_id for visit in vehicle.route):
            return None
        rest = without(vehicle.route, call_id)
        lims = self._limits_of(vehicle.route, limits)
        with_call = self._timeline(vehicle, vehicle.route, lims)
        without_call = self._timeline(vehicle, rest, lims)
        added = with_call.finish - without_call.finish
        if [visit.call_id for visit in vehicle.route[-2:]] == [call_id, call_id]:
            added -= with_call.held.get(call_id, 0.0)  # at the end: idle anyway
        pickup = with_call.pickup_at.get(call_id)
        wait = pickup - lims[call_id].earliest if pickup is not None else 0.0
        return self.score(added, wait)

    def _limits_of(
        self, route: Sequence[RouteStop], limits: Mapping[str, CallLimits]
    ) -> dict[str, _Limits]:
        return {visit.call_id: _Limits.of(limits[visit.call_id]) for visit in route}

    def best_insertion(
        self,
        vehicle: VehicleSnapshot,
        call: NewCall,
        limits: Mapping[str, CallLimits],
        bound: float | None = None,
    ) -> tuple[Assignment, float] | None:
        """The best valid insertion into this vehicle's route, with its score. With a
        `bound`, insertions that score more than it are not looked at (None if none is
        left): the caller already has something at least that good."""
        if call.party_size > vehicle.capacity:
            return None
        new_limits = self.limits_for(call)
        lims = self._limits_of(vehicle.route, limits)
        lims[call.call_id] = _Limits.of(new_limits)
        base = self._timeline(vehicle, vehicle.route, lims)
        pickup = RouteStop(call.pickup_stop_id, call.call_id, StopAction.PICKUP, call.party_size)
        dropoff = RouteStop(call.dropoff_stop_id, call.call_id, StopAction.DROPOFF, call.party_size)
        deadline = lims[call.call_id].deadline
        until = vehicle.accepts_pickups_until.timestamp() if vehicle.accepts_pickups_until else None
        free_at = vehicle.free_at.timestamp()
        party = call.party_size

        best: tuple[float, float, tuple[RouteStop, ...], float] | None = None
        route = list(vehicle.route)
        for i in range(vehicle.locked, len(route) + 1):
            # The vehicle leaves for the pickup no earlier than after visit i-1 of its
            # current route, so once that is past the deadline no later place works.
            leaves = base.after[i - 1] if i > 0 else free_at
            if leaves > deadline or (until is not None and leaves > until):
                break
            if base.load_before[i] + party > vehicle.capacity:
                continue  # no seats when the pickup would happen
            # The prefix is unchanged, so the pickup time at place i is known exactly; its
            # weighted wait alone already decides whether any j can beat what we have.
            previous = vehicle.route[i - 1].stop_id if i > 0 else vehicle.at_stop_id
            reach = leaves
            if previous is not None and previous != call.pickup_stop_id:
                reach += self.direct_s(previous, call.pickup_stop_id) + (DWELL_S if i > 0 else 0)
            wait_now = max(reach, lims[call.call_id].earliest) - lims[call.call_id].earliest
            limit = best[0] if best is not None else bound
            if previous is not None and limit is not None and self.score(0, wait_now) > limit:
                continue
            for j in range(i, len(route) + 1):
                if j > i and base.load_before[j] + party > vehicle.capacity:
                    break  # the party would overload the vehicle before its drop-off
                suffix = (pickup, *route[i:j], dropoff, *route[j:])
                tried = self._try(vehicle, base, lims, i, suffix, call.call_id)
                if tried is None:
                    continue
                finish, pickup_eta, dropoff_eta, held = tried
                wait = pickup_eta - lims[call.call_id].earliest
                added = finish - base.finish
                if i == len(route):  # appended: waiting for the rider holds up nothing
                    added -= held
                cost = self.score(added, wait)
                if bound is not None and cost > bound:
                    continue
                if best is not None and (cost, pickup_eta) >= best[:2]:
                    continue
                best = (cost, pickup_eta, (*route[:i], *suffix), dropoff_eta)
        if best is None:
            return None
        cost, pickup_eta, candidate, dropoff_eta = best
        wait = pickup_eta - lims[call.call_id].earliest
        assignment = Assignment(
            vehicle_id=vehicle.vehicle_id,
            route=candidate,
            pickup_eta=_at(pickup_eta),
            dropoff_eta=_at(dropoff_eta),
            est_wait_s=max(0, round(wait)),
            limits=new_limits,
        )
        return assignment, cost

    # ------------------------------------------------------------ route timing

    def _timeline(
        self,
        vehicle: VehicleSnapshot,
        route: Sequence[RouteStop],
        limits: Mapping[str, _Limits],
    ) -> _Timeline:
        """Drive the route on paper: arrival times, waiting for reservations, load."""
        timeline = _Timeline()
        moment = vehicle.free_at.timestamp()
        position = vehicle.position
        current_stop = vehicle.at_stop_id
        dwell_pending = False  # a dwell is spent at a stop before leaving it
        load = vehicle.onboard
        stops = self._stops
        for visit in route:
            timeline.load_before.append(load)
            if visit.stop_id != current_stop:
                target = stops[visit.stop_id].position
                travel = (
                    self.direct_s(current_stop, visit.stop_id)
                    if current_stop is not None
                    else self.travel_s(position, target)
                )
                moment += travel + (DWELL_S if dwell_pending else 0)
                position, current_stop = target, visit.stop_id
            dwell_pending = True
            if visit.action == StopAction.PICKUP:
                earliest = limits[visit.call_id].earliest
                if earliest > moment:  # never early
                    timeline.held[visit.call_id] = earliest - moment
                    moment = earliest
                timeline.pickup_at[visit.call_id] = moment
                load += visit.party_size
                if load > vehicle.capacity:
                    timeline.overloaded = True
            else:
                timeline.dropoff_at[visit.call_id] = moment
                load -= visit.party_size
            timeline.after.append(moment)
        timeline.load_before.append(load)
        timeline.finish = moment
        return timeline

    def _try(
        self,
        vehicle: VehicleSnapshot,
        base: _Timeline,
        limits: Mapping[str, _Limits],
        start: int,
        suffix: Sequence[RouteStop],
        new_call_id: str,
    ) -> tuple[float, float, float, float] | None:
        """Drive the route with the new call's pickup inserted at place `start`: the stops
        before it are as in `base`, so only `suffix` (the pickup and everything after it)
        is driven again, and the first broken rule ends the try. Returns (finish, the new
        rider's pickup, drop-off, how long the vehicle waits there for the rider), or None.
        The rules are those at the top of this module; the unchanged first part already met
        them in `base`."""
        current_stop: str | None
        if start > 0:
            moment = base.after[start - 1]
            previous = vehicle.route[start - 1].stop_id
            current_stop, position = previous, self._stops[previous].position
            dwell_pending = True
        else:
            moment = vehicle.free_at.timestamp()
            current_stop = vehicle.at_stop_id
            position = vehicle.position
            dwell_pending = False
        load = base.load_before[start]
        until = vehicle.accepts_pickups_until
        picked: dict[str, float] = {}
        new_dropoff = 0.0
        held = 0.0
        stops = self._stops
        for visit in suffix:
            if visit.stop_id != current_stop:
                target = stops[visit.stop_id].position
                travel = (
                    self.direct_s(current_stop, visit.stop_id)
                    if current_stop is not None
                    else self.travel_s(position, target)
                )
                moment += travel + (DWELL_S if dwell_pending else 0)
                position, current_stop = target, visit.stop_id
            dwell_pending = True
            call_id = visit.call_id
            call_limits = limits[call_id]
            if visit.action == StopAction.PICKUP:
                if call_id == new_call_id:
                    held = max(0.0, call_limits.earliest - moment)
                moment = max(moment, call_limits.earliest)  # never early
                if call_id == new_call_id:
                    if moment > call_limits.deadline:
                        return None
                    if until is not None and moment > until.timestamp():
                        return None
                else:
                    already = base.pickup_at.get(call_id)  # never make a late rider later
                    deadline = call_limits.deadline
                    if moment > (max(deadline, already) if already is not None else deadline):
                        return None
                picked[call_id] = moment
                load += visit.party_size
                if load > vehicle.capacity:
                    return None
            else:
                began = picked.get(call_id)
                if began is None:
                    began = base.pickup_at.get(call_id, call_limits.picked_up_at)
                if began is not None:
                    allowed = call_limits.max_ride_s
                    if call_id in base.dropoff_at:
                        base_start = base.pickup_at.get(call_id, call_limits.picked_up_at)
                        if base_start is not None:
                            allowed = max(allowed, base.dropoff_at[call_id] - base_start)
                    if moment - began > allowed + 1e-6:
                        return None
                if call_id == new_call_id:
                    new_dropoff = moment
                load -= visit.party_size
        return moment, picked[new_call_id], new_dropoff, held
