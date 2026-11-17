"""Ride requests (FR-SIM-03): when calls arrive and what each call asks for.

Arrivals follow a Poisson process whose rate changes by local hour: a morning peak
around 08:00, a smaller lunch bump and an evening peak around 18:00, and nothing at
night. At 1x the rates add up to about 150 calls per day per region.

How it works: within one local hour the rate is constant, so the gap to the next call
is an exponential random number. If that gap would cross into the next hour, we jump
to the start of that hour and draw again with the new rate (allowed because a Poisson
process has no memory).

Each call also gets its outcome up front (FR-SIM-06): about 15% are cancelled by the
rider, 5% rejected by the system and 4% no-shows; the rest are served. Deciding early,
from a dedicated random stream, keeps whole runs reproducible.

A region whose seed has a demand.json gets PersonaDemand instead (personas.py, D-195):
riders with homes and habits, weekday and weekend patterns and trips back home, for the
same interface. demand_for() picks the model.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from simulator.geo import distance_m
from simulator.inquiries import INQUIRIES_PER_DAY
from simulator.kinds import BookingType, CallChannel, Outcome
from simulator.personas import ERRAND, PersonaPlanner, resolve_stop
from simulator.world import SimStop, World

# Relative call volume per local hour 00..23 (morning and evening peaks, FR-SIM-03).
HOURLY_PROFILE: tuple[float, ...] = (
    0, 0, 0, 0, 0, 0,  # 00-05: no service
    2, 8, 10, 6, 4, 4,  # 06-11: morning peak at 08
    5, 4, 4, 4, 6, 9,  # 12-17: lunch bump, rising to the evening
    10, 6, 4, 2, 0, 0,  # 18-23: evening peak at 18, no service after 22
)  # fmt: skip

# SIM_ALL_DAY (D-115): the same peaks, and a few calls in every hour of the night.
ALL_DAY_PROFILE: tuple[float, ...] = tuple(max(weight, 2.0) for weight in HOURLY_PROFILE)


@dataclass(frozen=True)
class DemandSettings:
    calls_per_day: float = 150.0
    reservation_share: float = 0.10
    party_sizes: tuple[tuple[int, float], ...] = ((1, 0.80), (2, 0.15), (3, 0.05))
    phone_share: float = 0.15  # the rest book in the app
    rider_cancel_share: float = 0.15
    system_reject_share: float = 0.05
    no_show_share: float = 0.04
    min_trip_m: float = 800.0  # pickup and drop-off at least this far apart
    reservation_lead_min: tuple[int, int] = (30, 120)  # booked this far ahead (5-min steps)
    rider_cancel_after_s: tuple[int, int] = (60, 240)  # cancelling riders give up after
    # The longest wait for the pickup window to start that an on-demand rider accepts,
    # drawn per call (D-194); a longer quote is declined.
    quote_patience_min: tuple[int, int] = (15, 45)
    inquiries_per_day: float = INQUIRIES_PER_DAY  # riders' questions (FR-CS-04, inquiries.py)


@dataclass(frozen=True)
class CallPlan:
    """A new call, plus what will happen to it (the outcome is never shown to users)."""

    requested_at: datetime
    passenger_id: str
    passenger_public_id: str
    booking_type: BookingType
    channel: CallChannel
    reserved_for: datetime | None
    pickup_stop_id: str
    dropoff_stop_id: str
    party_size: int
    outcome: Outcome
    rider_cancel_after_s: int | None  # only for Outcome.RIDER_CANCELS
    # The longest wait for the pickup window to start that the rider accepts (D-194);
    # None: any quote is accepted (staff calls, reservations).
    patience_s: int | None = None
    # The outing a persona's call belongs to (D-195); a call back home is not made when
    # the call out did not get the rider there.
    tour: str | None = None
    returning: bool = False


class Demand(Protocol):
    """What the engine asks of a demand model."""

    def use_world(self, world: World) -> None: ...
    def rate_per_hour(self, at: datetime) -> float: ...
    def next_arrival(self, after: datetime) -> datetime: ...
    def plan_call(self, at: datetime) -> CallPlan | None: ...
    def pickup_weights(self, at: datetime) -> dict[str, float]: ...


def demand_for(world: World, rng: random.Random, settings: "DemandSettings") -> Demand:
    """Personas when the world has a demand profile (and no all-day profile, D-115),
    else calls at random by the hourly profile."""
    if world.demand_profile is not None and world.hourly_profile is None:
        return PersonaDemand(world, rng, settings)
    return DemandModel(world, rng, settings)


def draw_outcome(rng: random.Random, settings: "DemandSettings") -> tuple[Outcome, int | None]:
    """What will happen to a call (FR-SIM-06), and when a cancelling rider gives up."""
    roll = rng.random()
    if roll < settings.rider_cancel_share:
        return Outcome.RIDER_CANCELS, rng.randint(*settings.rider_cancel_after_s)
    if roll < settings.rider_cancel_share + settings.system_reject_share:
        return Outcome.SYSTEM_REJECTS, None
    if roll < settings.rider_cancel_share + settings.system_reject_share + settings.no_show_share:
        return Outcome.NO_SHOW, None
    return Outcome.SERVED, None


class DemandModel:
    def __init__(
        self, world: World, rng: random.Random, settings: DemandSettings | None = None
    ) -> None:
        self._world = world
        self._rng = rng
        self._settings = settings or DemandSettings()
        self._zone = ZoneInfo(world.timezone)
        self._profile = world.hourly_profile or HOURLY_PROFILE
        self._profile_total = sum(self._profile)
        if not world.passengers:
            raise ValueError("the world needs at least one passenger")
        if len(world.active_stops) < 2:
            raise ValueError("the world needs at least two active stops")

    def use_world(self, world: World) -> None:
        """Pick stops and riders from this world from now on (its stops changed)."""
        if len(world.active_stops) < 2:
            raise ValueError("the world needs at least two active stops")
        self._world = world

    # ------------------------------------------------------------ arrivals

    def rate_per_hour(self, at: datetime) -> float:
        """Expected calls per hour at this moment (depends on the local hour)."""
        hour = at.astimezone(self._zone).hour
        return self._settings.calls_per_day * self._profile[hour] / self._profile_total

    def next_arrival(self, after: datetime) -> datetime:
        """When the next call arrives (at or after `after`)."""
        moment = after
        for _ in range(24 * 8):  # at most a week of empty hours
            per_second = self.rate_per_hour(moment) / 3600
            boundary = self._next_hour(moment)
            if per_second > 0:
                gap_ms = round(self._rng.expovariate(per_second) * 1000)
                candidate = moment + timedelta(milliseconds=gap_ms)
                if candidate < boundary:
                    return candidate
            moment = boundary
        raise RuntimeError("no demand within a week; check the hourly profile")

    def _next_hour(self, moment: datetime) -> datetime:
        local = moment.astimezone(self._zone)
        hour_start = local.replace(minute=0, second=0, microsecond=0)
        return (hour_start + timedelta(hours=1)).astimezone(UTC)

    def pickup_weights(self, at: datetime) -> dict[str, float]:
        """Where the next on-demand call is expected to start: each stop's share (summing
        to 1). Pickups are drawn evenly from the stops that take on-demand calls, so every
        such stop has the same share; rebalancing (engine, D-193) reads this."""
        return even_weights(self._world)

    # ------------------------------------------------------------ call contents

    def plan_call(self, at: datetime) -> CallPlan:
        """Everything about a call arriving at `at` (FR-SIM-03, FR-SIM-06)."""
        rng = self._rng
        settings = self._settings

        reserved_for = None
        if rng.random() < settings.reservation_share:
            low, high = settings.reservation_lead_min
            lead = rng.randrange(low, high + 1, 5)
            for minutes in (lead, low):  # too late in the day? try the shortest lead
                candidate = (at + timedelta(minutes=minutes)).replace(second=0, microsecond=0)
                if self.rate_per_hour(candidate) > 0:  # only within service hours
                    reserved_for = candidate
                    break
        is_reservation = reserved_for is not None

        pickup = self._pick_stop(
            lambda stop: stop.serves(is_reservation),
            fallback=lambda stop: True,  # no stop takes this booking type: any active stop
        )
        dropoff = self._pick_stop(
            lambda stop: (
                stop.id != pickup.id
                and distance_m(stop.position, pickup.position) >= settings.min_trip_m
            ),
            fallback=lambda stop: stop.id != pickup.id,  # tiny service area
        )
        passenger = rng.choice(self._world.passengers)
        sizes, weights = zip(*settings.party_sizes, strict=True)
        party_size = rng.choices(sizes, weights)[0]
        channel = CallChannel.PHONE if rng.random() < settings.phone_share else CallChannel.APP

        outcome, cancel_after = draw_outcome(rng, settings)

        return CallPlan(
            requested_at=at,
            passenger_id=passenger.id,
            passenger_public_id=passenger.public_id,
            booking_type=BookingType.RESERVATION if is_reservation else BookingType.ON_DEMAND,
            channel=channel,
            reserved_for=reserved_for,
            pickup_stop_id=pickup.id,
            dropoff_stop_id=dropoff.id,
            party_size=party_size,
            outcome=outcome,
            rider_cancel_after_s=cancel_after,
        )

    def _pick_stop(
        self, accept: Callable[[SimStop], bool], *, fallback: Callable[[SimStop], bool]
    ) -> SimStop:
        """A random active stop that `accept`s; if there is none, one that `fallback` allows."""
        stops = self._world.active_stops
        candidates = [stop for stop in stops if accept(stop)]
        if not candidates:
            candidates = [stop for stop in stops if fallback(stop)]
        return self._rng.choice(candidates)


def even_weights(world: World) -> dict[str, float]:
    """Every stop that takes on-demand calls with the same share (summing to 1)."""
    stops = [stop for stop in world.active_stops if stop.serves(False)]
    stops = stops or list(world.active_stops)
    return {stop.id: 1 / len(stops) for stop in stops}


class PersonaDemand:
    """Calls from the personas of the world's demand profile (personas.py, D-195).

    The weekday volume is settings.calls_per_day; Saturdays and Sundays keep the profile's
    ratio to it. Outcomes (FR-SIM-06) are drawn as in DemandModel.
    """

    def __init__(self, world: World, rng: random.Random, settings: DemandSettings) -> None:
        profile = world.demand_profile
        if profile is None:
            raise ValueError("the world has no demand profile")
        if not world.passengers:
            raise ValueError("the world needs at least one passenger")
        if len(world.active_stops) < 2:
            raise ValueError("the world needs at least two active stops")
        self._world = world
        self._rng = rng
        self._settings = settings
        self._places = profile.places
        self._errands: dict[str, str] = {}  # outing -> the stop code its errand went to
        self.planner = PersonaPlanner(
            world,
            profile,
            rng.getrandbits(64),
            settings.calls_per_day,
            settings.reservation_lead_min,
            return_kept=1
            - settings.rider_cancel_share
            - settings.system_reject_share
            - settings.no_show_share,
        )

    def use_world(self, world: World) -> None:
        if len(world.active_stops) < 2:
            raise ValueError("the world needs at least two active stops")
        self._world = world
        self.planner.use_world(world)

    def rate_per_hour(self, at: datetime) -> float:
        return float(self.planner.per_hour(at))

    def next_arrival(self, after: datetime) -> datetime:
        return self.planner.next_time(after)

    def plan_call(self, at: datetime) -> CallPlan | None:
        """The planned call due now, with today's stops; None if its stops are gone."""
        planned = self.planner.pop()
        world = self._world
        reservation = planned.reserved_for is not None
        from_code = planned.from_code
        if from_code == ERRAND:  # back from an errand: from where it went
            from_code = self._errands.pop(planned.tour, ERRAND)
        pickup = resolve_stop(
            world,
            from_code,
            planned.from_kind,
            self._places,
            self._rng,
            reservation=reservation,
        )
        if pickup is None:
            return None
        dropoff = resolve_stop(
            world,
            planned.to_code,
            planned.to_kind,
            self._places,
            self._rng,
            reservation=None,
            avoid=pickup,
        )
        if dropoff is None or planned.rider >= len(world.passengers):
            return None
        if planned.to_code == ERRAND:
            self._errands[planned.tour] = dropoff.code
            if len(self._errands) > 2000:  # ways back that were never made
                del self._errands[next(iter(self._errands))]
        rider = world.passengers[planned.rider]
        outcome, cancel_after = draw_outcome(self._rng, self._settings)
        return CallPlan(
            requested_at=at,
            passenger_id=rider.id,
            passenger_public_id=rider.public_id,
            booking_type=BookingType.RESERVATION if reservation else BookingType.ON_DEMAND,
            channel=planned.channel,
            reserved_for=planned.reserved_for,
            pickup_stop_id=pickup.id,
            dropoff_stop_id=dropoff.id,
            party_size=planned.party_size,
            outcome=outcome,
            rider_cancel_after_s=cancel_after,
            tour=planned.tour,
            returning=planned.returning,
        )

    def pickup_weights(self, at: datetime) -> dict[str, float]:
        """The pickups planned for this hour and the next, by stop (summing to 1)."""
        by_code = {stop.code: stop for stop in self._world.active_stops if stop.serves(False)}
        counts: dict[str, float] = {}
        for code, count in self.planner.pickup_codes(at).items():
            stop = by_code.get(code)
            if stop is not None:
                counts[stop.id] = counts.get(stop.id, 0.0) + count
        total = sum(counts.values())
        if total <= 0:
            return even_weights(self._world)
        return {stop_id: count / total for stop_id, count in counts.items()}
