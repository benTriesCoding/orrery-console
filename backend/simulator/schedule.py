"""Vehicle status from the weekly schedule (FR-SIM-07).

A vehicle is
- in_service during service blocks (in_service, reserved_service, route_reservation,
  fixed_route),
- on_break during break blocks,
- idle during prep/wrap-up blocks (on duty, but not taking calls),
- offline outside every block.

Block times are local wall-clock minutes in the region's timezone (NFR-I18N-09) and
may run past midnight ("25:00" belongs to the previous service day). To answer
questions about an instant, the weekly blocks are turned into concrete UTC intervals
for the days around it.

The engine (4.5) uses next_change() to know when to switch a vehicle's status; the
KPI code (4.9) uses service_seconds() for in-service vehicle-hours.

SIM_ALL_DAY (D-115): around_the_clock() replaces a vehicle's week with service all day,
every day, so the demo shows moving vehicles at any hour; a vehicle without any schedule
stays offline. The stored schedule itself is not changed.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from simulator.kinds import BlockKind, LiveStatus
from simulator.world import SimBlock

SERVICE_KINDS = frozenset(
    {
        BlockKind.IN_SERVICE,
        BlockKind.RESERVED_SERVICE,
        BlockKind.ROUTE_RESERVATION,
        BlockKind.FIXED_ROUTE,
    }
)

_STATUS_BY_KIND = {
    **dict.fromkeys(SERVICE_KINDS, LiveStatus.IN_SERVICE),
    BlockKind.BREAK: LiveStatus.ON_BREAK,
    BlockKind.PREP_WRAPUP: LiveStatus.IDLE,
}

_LOOKAHEAD_DAYS = 8  # a week plus one day: enough to find the next change in any week


def status_for_kind(kind: BlockKind) -> LiveStatus:
    return _STATUS_BY_KIND[kind]


def around_the_clock(blocks: Iterable[SimBlock]) -> tuple[SimBlock, ...]:
    """In service 00:00-24:00 on every weekday if the vehicle has any block, else nothing."""
    if not tuple(blocks):
        return ()
    return tuple(SimBlock(weekday, 0, 24 * 60, BlockKind.IN_SERVICE) for weekday in range(7))


class VehicleSchedule:
    """One vehicle's weekly blocks, answering 'what status at instant t?' and 'until when?'."""

    def __init__(self, blocks: Iterable[SimBlock], timezone: str) -> None:
        self._blocks = tuple(blocks)
        self._zone = ZoneInfo(timezone)

    @property
    def has_blocks(self) -> bool:
        return bool(self._blocks)

    def intervals(
        self, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime, BlockKind]]:
        """Concrete blocks (UTC start, UTC end, kind) that overlap [start, end), sorted by start."""
        first_day = start.astimezone(self._zone).date() - timedelta(days=2)  # "25:00" blocks
        last_day = end.astimezone(self._zone).date()
        found = []
        day = first_day
        while day <= last_day:
            for block in self._blocks:
                if block.weekday != day.weekday():
                    continue
                block_start = self._at(day, block.start_min)
                block_end = self._at(day, block.end_min)
                if block_start < end and block_end > start:
                    found.append((block_start, block_end, block.kind))
            day += timedelta(days=1)
        found.sort(key=lambda interval: interval[0])
        return found

    def status_at(self, at: datetime) -> LiveStatus:
        for block_start, block_end, kind in self.intervals(at, at + timedelta(microseconds=1)):
            if block_start <= at < block_end:
                return status_for_kind(kind)
        return LiveStatus.OFFLINE

    def next_change(self, after: datetime) -> datetime | None:
        """The first moment after `after` at which the status differs (None if it never does)."""
        current = self.status_at(after)
        horizon = after + timedelta(days=_LOOKAHEAD_DAYS)
        boundaries = sorted(
            {moment for s, e, _ in self.intervals(after, horizon) for moment in (s, e)}
        )
        for moment in boundaries:
            if moment > after and self.status_at(moment) != current:
                return moment
        return None

    def service_seconds(self, start: datetime, end: datetime) -> float:
        """Seconds of service blocks inside [start, end) (breaks and prep excluded)."""
        total = 0.0
        for block_start, block_end, kind in self.intervals(start, end):
            if kind in SERVICE_KINDS:
                overlap = min(block_end, end) - max(block_start, start)
                total += max(0.0, overlap.total_seconds())
        return total

    def _at(self, day: date, minutes: int) -> datetime:
        """UTC instant of local `day` 00:00 plus `minutes` (minutes may exceed 24 h)."""
        local_midnight = datetime.combine(day, time(0), tzinfo=self._zone)
        return (local_midnight + timedelta(minutes=minutes)).astimezone(UTC)
