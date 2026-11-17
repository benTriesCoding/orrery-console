"""Simulated time (FR-SIM-01): runs SIM_SPEED times faster than the wall clock, and can pause.

The simulation itself never reads a clock. It is moved forward explicitly to a
given moment ("advance to 10:31:05"). In the API process, a loop asks this clock
what time it is in the simulation and advances to that moment; the 30-day
backfill and the tests skip the clock and advance as fast as the computer allows.
So a run depends only on the seed and on the moments it is advanced to, never on
how fast the computer is: that is what makes it deterministic.

All datetimes are timezone-aware (UTC in practice).
"""

import time
from collections.abc import Callable
from datetime import datetime, timedelta

MIN_SPEED = 1.0
MAX_SPEED = 60.0


def check_speed(speed: float) -> float:
    """Return the speed if it is within 1x-60x (FR-SIM-01), else raise ValueError."""
    if not MIN_SPEED <= speed <= MAX_SPEED:
        raise ValueError(f"speed must be between {MIN_SPEED:g} and {MAX_SPEED:g}")
    return float(speed)


class SimClock:
    """Simulated time: `now()` = start + (wall seconds elapsed x speed), frozen while paused.

    Changing the speed, pausing and resuming never make simulated time jump: the
    clock re-anchors itself at the current simulated moment first.

    `wall` is the source of real seconds (time.monotonic by default); tests pass
    a fake one so they do not have to wait.
    """

    def __init__(
        self,
        start: datetime,
        speed: float = 1.0,
        *,
        wall: Callable[[], float] = time.monotonic,
    ) -> None:
        _check_aware(start)
        self._wall = wall
        self._speed = check_speed(speed)
        self._paused = False
        self._anchor_sim = start
        self._anchor_wall = wall()

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def paused(self) -> bool:
        return self._paused

    def now(self) -> datetime:
        """The current simulated moment."""
        if self._paused:
            return self._anchor_sim
        elapsed = self._wall() - self._anchor_wall
        return self._anchor_sim + timedelta(seconds=elapsed * self._speed)

    def set_speed(self, speed: float) -> None:
        checked = check_speed(speed)
        self._rebase()
        self._speed = checked

    def pause(self) -> None:
        if not self._paused:
            self._rebase()
            self._paused = True

    def resume(self) -> None:
        if self._paused:
            self._anchor_wall = self._wall()
            self._paused = False

    def reset(self, start: datetime) -> None:
        """Jump to a new simulated moment (keeps the speed and the paused state)."""
        _check_aware(start)
        self._anchor_sim = start
        self._anchor_wall = self._wall()

    def wall_seconds_until(self, moment: datetime) -> float | None:
        """Real seconds until the simulation reaches `moment` (0 if past, None if paused)."""
        if self._paused:
            return None
        remaining = (moment - self.now()).total_seconds()
        return max(0.0, remaining / self._speed)

    def _rebase(self) -> None:
        self._anchor_sim = self.now()
        self._anchor_wall = self._wall()


def _check_aware(moment: datetime) -> None:
    if moment.tzinfo is None:
        raise ValueError("simulated time needs a timezone-aware datetime")
