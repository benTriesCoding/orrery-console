"""Run the simulator on its own, without the API or a database (FR-SIM-01).

From the backend/ folder:

    python -m simulator                       # one day of the demo region, as fast as possible
    python -m simulator --days 7 --seed 7     # a week with another seed
    python -m simulator --events 20           # also print the first 20 events
    python -m simulator --live --speed 60     # follow the service live, 60x faster than real time

Fast-forward runs start at local midnight of --start (default: today in the region's
timezone) and print a summary. The same seed and start always print the same output
(FR-SIM-01 determinism). --live starts now and prints each event as it happens; stop
it with Ctrl+C or let --minutes run out.

The world comes from a seed folder (default: seed/daejeon-demo/), see seed_world.py.
"""

import argparse
import sys
import time
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from simulator.clock import MAX_SPEED, MIN_SPEED, SimClock
from simulator.demand import DemandSettings
from simulator.engine import Engine
from simulator.kinds import CallStatus
from simulator.records import EventRecord, ListSink
from simulator.seed_world import load_seed_world
from simulator.world import World

DEFAULT_SEED_DIR = Path(__file__).resolve().parents[2] / "seed" / "daejeon-demo"


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m simulator", description="Run the Orrery demo simulator on its own."
    )
    parser.add_argument("--seed", type=int, default=42, help="random seed (SIM_SEED)")
    parser.add_argument("--seed-dir", type=Path, default=DEFAULT_SEED_DIR, help="region folder")
    parser.add_argument("--start", type=date.fromisoformat, help="first day, YYYY-MM-DD")
    parser.add_argument("--days", type=float, default=1.0, help="days to simulate")
    parser.add_argument("--events", type=int, default=0, help="print the first N events")
    parser.add_argument("--live", action="store_true", help="follow the service in real time")
    parser.add_argument("--speed", type=float, default=60.0, help="live: time multiplier")
    parser.add_argument("--minutes", type=float, default=5.0, help="live: stop after N minutes")
    args = parser.parse_args(argv)
    if not MIN_SPEED <= args.speed <= MAX_SPEED:
        parser.error(f"--speed must be between {MIN_SPEED:g} and {MAX_SPEED:g}")
    if args.days <= 0:
        parser.error("--days must be positive")
    return args


def describe(event: EventRecord, zone: ZoneInfo) -> str:
    """One line per event, e.g. '08:03:12  passenger_boarded       DJ02  stop=DJ17 ...'."""
    params = {key: value for key, value in event.params.items() if key != "vehicle"}
    details = " ".join(f"{key}={value}" for key, value in params.items())
    vehicle = str(event.params.get("vehicle") or "")
    clock = event.ts.astimezone(zone).strftime("%H:%M:%S")
    return f"{clock}  {event.type.value:<24} {vehicle:<5} {details}".rstrip()


def summary(sink: ListSink, days: float | None) -> list[str]:
    """Totals of a run; with `days`, also averages per day."""
    calls = list(sink.calls.values())
    total = len(calls) or 1
    statuses = Counter(call.status for call in calls)
    lines = [f"calls: {len(calls)}" + (f" ({len(calls) / days:.1f} per day)" if days else "")]
    for status in CallStatus:
        if statuses[status]:
            lines.append(
                f"  {status.value:<17}{statuses[status]:>6}  {statuses[status] / total:6.1%}"
            )
    waits = [
        (call.picked_up_at - (call.reserved_for or call.requested_at)).total_seconds()
        for call in calls
        if call.status == CallStatus.COMPLETED and call.picked_up_at is not None
    ]
    if waits:
        lines.append(f"average wait (completed calls): {sum(waits) / len(waits) / 60:.1f} min")
    distance_km = sum(trip.distance_m for trip in sink.trips) / 1000
    pooled = sum(1 for trip in sink.trips if len(trip.call_ids) >= 2)
    lines.append(f"trips: {len(sink.trips)} ({pooled} with riders of 2+ calls)")
    per_day = f" ({distance_km / days:.1f} km per day)" if days else ""
    lines.append(f"distance driven: {distance_km:.1f} km{per_day}")
    lines.append(f"events: {len(sink.events)}")
    return lines


def region_demand(world: World) -> DemandSettings:
    """The region's own weekday volume (its demand.json, D-195), or the default."""
    profile = world.demand_profile
    return DemandSettings(calls_per_day=profile.weekday) if profile else DemandSettings()


def run_fast(args: argparse.Namespace) -> None:
    world = load_seed_world(args.seed_dir)
    zone = ZoneInfo(world.timezone)
    first_day = args.start or datetime.now(zone).date()
    start = datetime(first_day.year, first_day.month, first_day.day, tzinfo=zone).astimezone(UTC)
    sink = ListSink()
    engine = Engine(world, seed=args.seed, start=start, sink=sink, demand=region_demand(world))
    engine.advance_to(start + timedelta(days=args.days))

    print(
        f"Region {world.region_id}, seed {args.seed}: {args.days:g} day(s) from "
        f"{first_day.isoformat()} 00:00 ({world.timezone}), "
        f"{len(world.vehicles)} vehicles, {len(world.stops)} stops"
    )
    for line in summary(sink, args.days):
        print(line)
    if args.events:
        print(f"first {min(args.events, len(sink.events))} events:")
        for event in sink.events[: args.events]:
            print("  " + describe(event, zone))


class _PrintingSink(ListSink):
    def __init__(self, zone: ZoneInfo) -> None:
        super().__init__()
        self._zone = zone

    def event(self, event: EventRecord) -> None:
        super().event(event)
        print(describe(event, self._zone), flush=True)


def run_live(args: argparse.Namespace) -> None:
    world = load_seed_world(args.seed_dir)
    zone = ZoneInfo(world.timezone)
    start = datetime.now(UTC)
    clock = SimClock(start, speed=args.speed)
    sink = _PrintingSink(zone)
    engine = Engine(world, seed=args.seed, start=start, sink=sink, demand=region_demand(world))
    print(f"Region {world.region_id} live at {args.speed:g}x; Ctrl+C to stop", flush=True)
    stop_at = time.monotonic() + args.minutes * 60
    try:
        while time.monotonic() < stop_at:
            engine.advance_to(clock.now())
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    print(f"simulated {(engine.now - start).total_seconds() / 60:.0f} minutes")
    for line in summary(sink, None):
        print(line)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.live:
        run_live(args)
    else:
        run_fast(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
