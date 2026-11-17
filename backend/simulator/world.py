"""What the simulator is told about the world: stops, vehicles, schedules, riders, rules.

These are plain, read-only records. MockProvider builds them from its database
tables; the standalone runner builds them from the seed files (simulator/seed_world.py).
IDs are opaque strings chosen by whoever builds the world.

Schedule times are local wall-clock minutes after midnight in the region's timezone
(NFR-I18N-09), from 0 to 29*60+59, so a block can run past midnight ("25:00").
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from simulator.geo import LatLng
from simulator.kinds import BlockKind, StopCallType
from simulator.roads import RoadNetwork
from simulator.suspensions import SimSuspension

if TYPE_CHECKING:
    from simulator.personas import DemandProfile


def hhmm_to_minutes(value: str) -> int:
    """'06:30' -> 390; accepts 00:00-29:59 like the schedule tables."""
    hours, minutes = value.split(":")
    total = int(hours) * 60 + int(minutes)
    if not 0 <= total < 30 * 60 or not 0 <= int(minutes) < 60:
        raise ValueError(f"time out of range: {value!r}")
    return total


@dataclass(frozen=True)
class SimStop:
    id: str
    code: str
    position: LatLng
    call_type: StopCallType
    active: bool = True
    area_id: str | None = None  # the service area it belongs to (suspensions by area)

    def serves(self, booking_is_reservation: bool) -> bool:
        """Can a call of this booking type start here? (Stop call types, requirements 5.3.)"""
        wanted = StopCallType.RESERVATION if booking_is_reservation else StopCallType.ON_DEMAND
        return self.active and self.call_type in (wanted, StopCallType.BOTH)


@dataclass(frozen=True)
class SimBlock:
    """One block of a vehicle's week (0 = Monday), local minutes [start, end)."""

    weekday: int
    start_min: int
    end_min: int
    kind: BlockKind

    @classmethod
    def from_hhmm(cls, weekday: int, start: str, end: str, kind: str) -> "SimBlock":
        return cls(weekday, hhmm_to_minutes(start), hhmm_to_minutes(end), BlockKind(kind))


@dataclass(frozen=True)
class SimVehicle:
    id: str
    name: str  # display name, e.g. "DJ01"
    operator_id: str
    capacity: int
    home_stop_id: str  # where the vehicle waits while off duty
    driver_id: str | None = None
    blocks: tuple[SimBlock, ...] = ()


@dataclass(frozen=True)
class SimPassenger:
    id: str
    public_id: str  # e.g. "DJ000123", shown in events and trip history


@dataclass(frozen=True)
class SimRules:
    """Operating rules for one operator (requirements 9.1 defaults)."""

    max_wait_s: int = 3600
    max_detour_pct: int = 50


@dataclass(frozen=True)
class World:
    region_id: str
    timezone: str  # IANA name, e.g. "Asia/Seoul"
    stops: tuple[SimStop, ...]
    vehicles: tuple[SimVehicle, ...]
    passengers: tuple[SimPassenger, ...]
    rules: Mapping[str, SimRules] = field(default_factory=dict)  # by operator ID
    # Relative call volume per local hour 00..23; None = the standard profile
    # (simulator/demand.py HOURLY_PROFILE). SIM_ALL_DAY uses ALL_DAY_PROFILE (D-115).
    hourly_profile: tuple[float, ...] | None = None
    # Language of the riders' inquiries ("ko", "en"; FR-CS-04); None = riders send none.
    inquiry_locale: str | None = None
    # Planned pauses of service (FR-ADM-02, suspensions.py); Engine.set_suspensions() later.
    suspensions: tuple[SimSuspension, ...] = ()
    # The region's roads (roads.py, D-190); None = straight lines between stops.
    roads: RoadNetwork | None = field(default=None, compare=False, repr=False)
    # Who rides where and when (personas.py, D-195); None = calls at random by the hourly
    # profile (demand.py DemandModel).
    demand_profile: "DemandProfile | None" = field(default=None, compare=False, repr=False)

    # Lookups built once when the World is created (it is read-only afterwards).
    stops_by_id: dict[str, SimStop] = field(init=False, repr=False, compare=False)
    active_stops: tuple[SimStop, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # A frozen dataclass forbids normal assignment, even here; object.__setattr__ is
        # the standard way to fill in derived fields once.
        object.__setattr__(self, "stops_by_id", {stop.id: stop for stop in self.stops})
        object.__setattr__(self, "active_stops", tuple(s for s in self.stops if s.active))

    def rules_for(self, operator_id: str) -> SimRules:
        return self.rules.get(operator_id, SimRules())
