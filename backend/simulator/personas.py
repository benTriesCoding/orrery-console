"""Demand from invented personas (PLAN 13.5, D-195): who rides, where to and when.

A region's seed folder may hold a demand.json with its volume per kind of day, the share of
each persona among its riders, and which stops are homes, workplaces, schools, clinics,
markets, places to go out and transit hubs (in the app, SIM_CALLS_PER_DAY sets every
region's weekday volume and the file only the weekend ratio, D-197):

    {
      "calls_per_day": {"weekday": 300, "saturday": 220, "sunday": 170},
      "personas": {"commuter": 0.3, "student": 0.2, "senior": 0.2,
                   "shift_worker": 0.1, "shopper": 0.2},
      "places": {"home": ["DJ4", "DJ13"], "work": ["DJ1"], "school": ["DJ7"], ...}
    }

Every rider then gets, once and always the same for the same seed: a persona, a home stop,
one or two usual stops of each kind of place their persona goes to, and how regular a
rider they are (a few ride most days, many now and then). Each day the region's volume is
turned into outings: a persona's outing (a commuter to work at about 07:50, a senior to a
clinic at about 09:30 and back after an hour and a half...) is drawn in proportion to how
common it is on that kind of day, then a rider of that persona, the regular ones more
often. An outing is a call from home to the usual stop and, for most, a call back later.
One outing in ten goes to any stop instead (an errand, never booked ahead; the stop is
chosen when the call is made), so stops added in the console get riders at once. Times
scatter around the outing's usual time; nothing starts before 06:05 or after 21:30, a way
back after 21:45 is not made, and a rider goes out at most twice a day. Some outings are
booked ahead as reservations (seniors to a clinic most often); a stop that takes only
reservations is always booked ahead, one that takes only on-demand calls never. A rider
whose call out did not get them there (cancelled or a no-show) does not call for the way
back (the engine checks).

The outings of a day come from a random generator of that day alone, so a day is the same
whenever it is simulated. Stops are looked up when a call is made, so stops changed in
the console count: an inactive stop is replaced by another active stop of the same kind.
The kinds of outing per persona are in PERSONAS below, easy to change.
"""

import json
import math
import random
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from simulator.geo import distance_m
from simulator.kinds import CallChannel
from simulator.world import SimStop, World

DEMAND_FILE = "demand.json"
DAY_TYPES = ("weekday", "saturday", "sunday")
PLACE_KINDS = ("home", "work", "school", "clinic", "market", "leisure", "transit")
FIRST_START_MIN = 6 * 60 + 5  # 06:05: the first vehicles are on the road
LAST_START_MIN = 21 * 60 + 30  # 21:30: the last outing still leaves
LAST_RETURN_MIN = 21 * 60 + 45  # 21:45: no way back later than this
MAX_OUTINGS = 2  # a rider goes out at most this often a day (more when calls far outnumber riders)
ERRAND_SHARE = 0.1  # outings to any stop instead of the usual one (new stops get riders too)
ERRAND = ""  # the stop code of an errand: chosen when the call is made
MIN_TRIP_M = 800.0  # an errand goes at least this far


class DemandDataError(ValueError):
    """A demand.json that cannot be used; the message says what is wrong."""


@dataclass(frozen=True)
class Outing:
    """One kind of trip a persona makes: to a kind of place around a time, maybe back.

    weight: how many such outings a rider of the persona makes on such a day, relative to
    the other outings (only the ratios count: the region's volume sets the total).
    """

    days: frozenset[str]  # DAY_TYPES on which it happens
    weight: float
    to: tuple[str, ...]  # kinds of place, one chosen at random
    leave_min: int  # usual local time of leaving home (minutes after midnight)
    leave_sd_min: int  # spread around it (normal distribution)
    stay_min: int  # usual time there before the way back
    stay_sd_min: int
    return_share: float  # share of outings with a call back home
    reservation_share: float  # share booked ahead (when the stops take reservations)


@dataclass(frozen=True)
class Persona:
    outings: tuple[Outing, ...]
    phone_share: float  # calls by phone (the rest in the app)
    party_sizes: tuple[tuple[int, float], ...] = ((1, 0.85), (2, 0.12), (3, 0.03))


_WEEKDAY = frozenset({"weekday"})
_WEEKEND = frozenset({"saturday", "sunday"})
_EVERY_DAY = frozenset(DAY_TYPES)

# The personas' outings (invented). Times are local; weights per kind of day.
PERSONAS: Mapping[str, Persona] = {
    "commuter": Persona(
        outings=(
            Outing(_WEEKDAY, 0.70, ("work", "transit"), 470, 35, 570, 45, 0.90, 0.05),
            Outing(_WEEKEND, 0.20, ("leisure", "market"), 660, 120, 150, 60, 0.85, 0.05),
        ),
        phone_share=0.05,
    ),
    "student": Persona(
        outings=(
            Outing(_WEEKDAY, 0.75, ("school",), 480, 15, 420, 60, 0.90, 0.0),
            Outing(_WEEKDAY, 0.15, ("leisure",), 960, 45, 90, 30, 0.70, 0.0),
            Outing(_WEEKEND, 0.25, ("leisure", "market"), 780, 120, 150, 60, 0.80, 0.0),
        ),
        phone_share=0.02,
        party_sizes=((1, 0.90), (2, 0.10)),
    ),
    "senior": Persona(
        outings=(
            Outing(_WEEKDAY, 0.25, ("clinic",), 570, 45, 90, 30, 0.95, 0.35),
            Outing(_WEEKDAY, 0.20, ("market",), 630, 60, 75, 30, 0.90, 0.10),
            Outing(frozenset({"saturday"}), 0.15, ("market",), 630, 60, 75, 30, 0.90, 0.10),
            Outing(frozenset({"sunday"}), 0.20, ("leisure",), 600, 60, 120, 40, 0.90, 0.10),
        ),
        phone_share=0.45,
        party_sizes=((1, 0.75), (2, 0.25)),
    ),
    "shift_worker": Persona(
        outings=(
            Outing(_EVERY_DAY, 0.30, ("work",), 375, 15, 480, 20, 0.90, 0.05),  # early shift
            Outing(_EVERY_DAY, 0.25, ("work",), 810, 20, 450, 20, 0.90, 0.05),  # late shift
        ),
        phone_share=0.05,
        party_sizes=((1, 1.0),),
    ),
    "shopper": Persona(
        outings=(
            Outing(_WEEKDAY, 0.30, ("market",), 690, 120, 90, 40, 0.85, 0.05),
            Outing(_WEEKDAY, 0.10, ("leisure",), 900, 120, 120, 40, 0.80, 0.05),
            Outing(frozenset({"saturday"}), 0.45, ("market",), 660, 120, 100, 40, 0.85, 0.05),
            Outing(frozenset({"saturday"}), 0.25, ("leisure",), 840, 120, 150, 50, 0.80, 0.05),
            Outing(frozenset({"sunday"}), 0.30, ("market",), 690, 120, 90, 40, 0.85, 0.05),
            Outing(frozenset({"sunday"}), 0.30, ("leisure",), 780, 120, 150, 50, 0.80, 0.05),
        ),
        phone_share=0.10,
        party_sizes=((1, 0.60), (2, 0.30), (3, 0.10)),
    ),
}


@dataclass(frozen=True)
class DemandProfile:
    """A region's demand.json, checked."""

    calls_per_day: Mapping[str, float]  # by DAY_TYPES
    personas: Mapping[str, float]  # share of riders, summing to 1
    places: Mapping[str, tuple[str, ...]]  # kind -> stop codes

    @property
    def weekday(self) -> float:
        return self.calls_per_day["weekday"]

    @classmethod
    def from_data(cls, data: Any, stop_codes: Sequence[str]) -> "DemandProfile":
        """Check a parsed demand.json against the region's stop codes, all at once."""
        problems: list[str] = []
        if not isinstance(data, dict):
            raise DemandDataError("demand.json: expected an object")
        volumes = data.get("calls_per_day")
        calls: dict[str, float] = {}
        if not isinstance(volumes, dict) or set(volumes) != set(DAY_TYPES):
            problems.append(f"calls_per_day needs exactly {', '.join(DAY_TYPES)}")
        else:
            for day_type in DAY_TYPES:
                value = volumes[day_type]
                if not isinstance(value, int | float) or isinstance(value, bool) or value < 0:
                    problems.append(f"calls_per_day.{day_type} must be a number of 0 or more")
                else:
                    calls[day_type] = float(value)
        shares = data.get("personas")
        personas: dict[str, float] = {}
        if not isinstance(shares, dict) or not shares:
            problems.append("personas needs at least one persona with its share")
        else:
            for name, share in shares.items():
                if name not in PERSONAS:
                    problems.append(f"unknown persona {name!r} (known: {', '.join(PERSONAS)})")
                elif not isinstance(share, int | float) or isinstance(share, bool) or share <= 0:
                    problems.append(f"personas.{name} must be a share above 0")
                else:
                    personas[name] = float(share)
        places_in = data.get("places")
        places: dict[str, tuple[str, ...]] = {}
        known = set(stop_codes)
        if not isinstance(places_in, dict):
            problems.append("places needs the stop codes per kind of place")
        else:
            for kind, codes in places_in.items():
                if kind not in PLACE_KINDS:
                    problems.append(
                        f"unknown kind of place {kind!r} (known: {', '.join(PLACE_KINDS)})"
                    )
                    continue
                if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
                    problems.append(f"places.{kind} must be a list of stop codes")
                    continue
                unknown = [code for code in codes if code not in known]
                if unknown:
                    problems.append(f"places.{kind}: no such stop {', '.join(unknown)}")
                places[kind] = tuple(codes)
            if not places.get("home"):
                problems.append("places.home needs at least one stop")
        if problems:
            raise DemandDataError("demand.json: " + "; ".join(problems))
        total = sum(personas.values())
        return cls(
            calls_per_day=calls,
            personas={name: share / total for name, share in personas.items()},
            places=places,
        )


def load_demand_profile(folder: Path, stop_codes: Sequence[str]) -> DemandProfile | None:
    """The folder's demand.json, checked; None if it has none."""
    path = folder / DEMAND_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DemandDataError(f"{path.name}: {error}") from error
    return DemandProfile.from_data(data, stop_codes)


def day_type(day: date) -> str:
    weekday = day.weekday()
    return "saturday" if weekday == 5 else "sunday" if weekday == 6 else "weekday"


# ---------------------------------------------------------------- riders and outings


@dataclass(frozen=True)
class Rider:
    index: int  # in world.passengers
    persona: str
    home: str  # stop code
    usual: Mapping[str, tuple[str, ...]]  # kind -> the stop codes they go to
    regularity: float  # relative chance of being the one who rides


@dataclass(frozen=True)
class PlannedCall:
    """One call of a day's outings, before its stops are looked up (at call time)."""

    requested_at: datetime
    reserved_for: datetime | None
    rider: int
    from_code: str
    from_kind: str  # to find another stop of the kind if this one is inactive
    to_code: str
    to_kind: str
    party_size: int
    channel: CallChannel
    tour: str  # the outing; returning calls carry the same
    returning: bool


@dataclass
class _Day:
    calls: list[PlannedCall]
    per_hour: Counter[int] = field(default_factory=Counter)  # requests per local hour
    pickups: dict[int, Counter[str]] = field(default_factory=dict)  # hour -> on-demand pickups


class PersonaPlanner:
    """Turns a DemandProfile into each day's calls (see the module docstring)."""

    def __init__(
        self,
        world: World,
        profile: DemandProfile,
        base_seed: int,
        calls_per_day: float,
        reservation_lead_min: tuple[int, int],
        return_kept: float = 1.0,
    ) -> None:
        self._profile = profile
        self._zone = ZoneInfo(world.timezone)
        self._base = base_seed
        weekday = profile.weekday
        self._scale = calls_per_day / weekday if weekday > 0 else 0.0
        self._lead = reservation_lead_min
        self._return_kept = return_kept  # share of ways out that get the rider there
        self._call_types = {stop.code: stop for stop in world.stops}
        self._days: dict[date, _Day] = {}
        self._queue: deque[PlannedCall] = deque()
        self._next_day: date | None = None
        self.riders = self._make_riders(world)
        self._by_persona: dict[str, list[Rider]] = {}
        for rider in self.riders:
            self._by_persona.setdefault(rider.persona, []).append(rider)

    def calls_on(self, day: date) -> float:
        return self._profile.calls_per_day[day_type(day)] * self._scale

    # ------------------------------------------------------------ riders

    def _make_riders(self, world: World) -> list[Rider]:
        rng = random.Random(f"{self._base}:riders")
        names = list(self._profile.personas)
        shares = [self._profile.personas[name] for name in names]
        codes = [stop.code for stop in world.stops if stop.active] or [s.code for s in world.stops]
        homes = list(self._profile.places.get("home", ())) or codes
        riders = []
        for index in range(len(world.passengers)):
            persona = rng.choices(names, shares)[0]
            kinds = sorted({kind for outing in PERSONAS[persona].outings for kind in outing.to})
            home = rng.choice(homes)
            usual: dict[str, tuple[str, ...]] = {}
            for kind in kinds:
                choices = [code for code in self._profile.places.get(kind, ()) if code != home]
                choices = choices or [code for code in codes if code != home]
                count = 2 if kind in ("market", "leisure") else 1
                usual[kind] = tuple(rng.sample(choices, min(count, len(choices))))
            regularity = min(rng.lognormvariate(0.0, 0.6), 5.0)
            riders.append(Rider(index, persona, home, usual, regularity))
        return riders

    # ------------------------------------------------------------ days

    def day(self, day: date) -> _Day:
        found = self._days.get(day)
        if found is None:
            found = self._plan_day(day)
            self._days[day] = found
            for old in sorted(self._days)[:-4]:  # keep a few days around
                del self._days[old]
        return found

    def _plan_day(self, day: date) -> _Day:
        rng = random.Random(f"{self._base}:{day.isoformat()}")
        kind_of_day = day_type(day)
        options: list[tuple[str, Outing]] = []
        weights: list[float] = []
        for name, share in self._profile.personas.items():
            if not self._by_persona.get(name):
                continue
            for outing in PERSONAS[name].outings:
                if kind_of_day in outing.days:
                    options.append((name, outing))
                    weights.append(share * outing.weight)
        target = self.calls_on(day)
        calls: list[PlannedCall] = []
        if options and target > 0:
            # Outings until the day's calls reach its volume, counting a way back as only as
            # likely as the way out getting the rider there (the engine drops the others).
            goal = max(0.0, rng.gauss(target, math.sqrt(target)))
            expected = 0.0
            outings: Counter[int] = Counter()  # per rider: at most MAX_OUTINGS a day...
            cap = max(MAX_OUTINGS, math.ceil(goal / max(1, len(self.riders))))  # ...or more
            for number in range(int(goal * 4) + 10):
                if expected >= goal:
                    break
                name, outing = rng.choices(options, weights)[0]
                riders = self._by_persona[name]
                rider = rng.choices(riders, [r.regularity for r in riders])[0]
                if outings[rider.index] >= cap:
                    continue
                made = self._outing(rng, day, f"{day.isoformat()}:{number}", rider, outing)
                if made:
                    outings[rider.index] += 1
                expected += sum(self._return_kept if c.returning else 1.0 for c in made)
                calls += made
        calls.sort(key=lambda call: (call.requested_at, call.tour, call.returning))
        planned = _Day(calls)
        for call in calls:
            hour = call.requested_at.astimezone(self._zone).hour
            planned.per_hour[hour] += 1
            if call.reserved_for is None:
                planned.pickups.setdefault(hour, Counter())[call.from_code] += 1
        return planned

    def _outing(
        self, rng: random.Random, day: date, tour: str, rider: Rider, outing: Outing
    ) -> list[PlannedCall]:
        persona = PERSONAS[rider.persona]
        kind = rng.choice(outing.to)
        destination = rng.choice(rider.usual.get(kind) or (rider.home,))
        errand = rng.random() < ERRAND_SHARE
        if errand:
            destination, kind = ERRAND, "any"
        elif destination == rider.home:
            return []
        leave = rng.gauss(outing.leave_min, outing.leave_sd_min)
        if leave > LAST_START_MIN:
            return []
        leave = max(leave, FIRST_START_MIN)
        sizes, size_weights = zip(*persona.party_sizes, strict=True)
        party = rng.choices(sizes, size_weights)[0]
        phone = rng.random() < persona.phone_share
        channel = CallChannel.PHONE if phone else CallChannel.APP
        booked = rng.random() < outing.reservation_share and not errand
        calls = [
            self._call(
                rng,
                day,
                leave,
                booked,
                rider,
                (rider.home, "home"),
                (destination, kind),
                party,
                channel,
                tour,
                returning=False,
            )
        ]
        if rng.random() < outing.return_share:
            back = leave + 15 + max(15.0, rng.gauss(outing.stay_min, outing.stay_sd_min))
            if back <= LAST_RETURN_MIN:
                booked_back = rng.random() < outing.reservation_share and not errand
                calls.append(
                    self._call(
                        rng,
                        day,
                        back,
                        booked_back,
                        rider,
                        (destination, kind),
                        (rider.home, "home"),
                        party,
                        channel,
                        tour,
                        returning=True,
                    )
                )
        return calls

    def _call(
        self,
        rng: random.Random,
        day: date,
        minutes: float,
        booked: bool,
        rider: Rider,
        origin: tuple[str, str],  # stop code and kind of place
        destination: tuple[str, str],
        party: int,
        channel: CallChannel,
        tour: str,
        *,
        returning: bool,
    ) -> PlannedCall:
        stop = self._call_types.get(origin[0])
        if stop is not None and stop.active and not stop.serves(booked):
            booked = not booked  # a stop for reservations only, or for on-demand calls only
        midnight = datetime(day.year, day.month, day.day, tzinfo=self._zone)
        at = (midnight + timedelta(milliseconds=round(minutes * 60_000))).astimezone(UTC)
        reserved_for = None
        if booked:
            reserved_for = at.replace(minute=at.minute - at.minute % 5, second=0, microsecond=0)
            low, high = self._lead
            at = reserved_for - timedelta(minutes=rng.randrange(low, high + 1, 5))
        return PlannedCall(
            requested_at=at,
            reserved_for=reserved_for,
            rider=rider.index,
            from_code=origin[0],
            from_kind=origin[1],
            to_code=destination[0],
            to_kind=destination[1],
            party_size=party,
            channel=channel,
            tour=tour,
            returning=returning,
        )

    # ------------------------------------------------------------ the queue of calls

    def use_world(self, world: World) -> None:
        """Stops changed: later days book ahead by the stops' new call types."""
        self._call_types = {stop.code: stop for stop in world.stops}

    def next_time(self, after: datetime) -> datetime:
        """When the next planned call comes, at or after `after`."""
        local_day = after.astimezone(self._zone).date()
        if self._next_day is None:
            self._next_day = local_day
        while True:
            while self._queue and self._queue[0].requested_at < after:
                self._queue.popleft()
            if self._queue:
                return self._queue[0].requested_at
            if self._next_day > local_day + timedelta(days=8):
                raise RuntimeError("no demand within a week; check demand.json")
            self._queue.extend(self.day(self._next_day).calls)
            self._next_day += timedelta(days=1)

    def pop(self) -> PlannedCall:
        return self._queue.popleft()

    def per_hour(self, at: datetime) -> int:
        local = at.astimezone(self._zone)
        return self.day(local.date()).per_hour[local.hour]

    def pickup_codes(self, at: datetime) -> Counter[str]:
        """Where on-demand calls of this hour and the next start, by stop code."""
        local = at.astimezone(self._zone)
        found: Counter[str] = Counter()
        for moment in (local, local + timedelta(hours=1)):
            found.update(self.day(moment.date()).pickups.get(moment.hour, Counter()))
        return found


def resolve_stop(
    world: World,
    code: str,
    kind: str,
    places: Mapping[str, tuple[str, ...]],
    rng: random.Random,
    *,
    reservation: bool | None,
    avoid: SimStop | None = None,
) -> SimStop | None:
    """The active stop with this code, or another active stop of the same kind (or any),
    that serves the booking type when one is given; None if there is none at all."""

    def usable(stop: SimStop) -> bool:
        if not stop.active or (avoid is not None and stop.id == avoid.id):
            return False
        return reservation is None or stop.serves(reservation)

    by_code = {stop.code: stop for stop in world.stops}
    stop = by_code.get(code)
    if stop is not None and usable(stop):
        return stop
    same_kind = [by_code[c] for c in places.get(kind, ()) if c in by_code and usable(by_code[c])]
    choices = same_kind or [s for s in world.active_stops if usable(s)]
    if avoid is not None:
        far = [s for s in choices if distance_m(s.position, avoid.position) >= 800]
        choices = far or choices
    return rng.choice(choices) if choices else None
