// Trip history (map) (FR-OPS-05..09) without the components: the window chosen in the URL
// and its defaults, the link from a trip in the list, the API query, what the map and the
// side panel show, and the playback: where the vehicle was at a moment of the window. The
// window is in the region's own time, like every date filter.
import type {
  LiveEvent,
  Stop,
  TimedPoint,
  Trip,
  TripReplay,
  TripReplayQuery,
} from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { regionToday, toRegionDate, toRegionTime } from "../../format";
import type { LatLngTuple } from "../../map/derive";

export const REPLAY_PATH = "/operations/history/map";
/** The window lengths offered, in minutes (FR-OPS-05: 30 by default). */
export const REPLAY_WINDOWS = [15, 30, 60, 120, 240] as const;
export const DEFAULT_MINUTES = 30;

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

export interface ReplayFilters {
  operatorId?: string;
  vehicleId?: string;
  /** Region-local day, "YYYY-MM-DD". */
  date: string;
  /** Region-local start of the window, "HH:mm". */
  startTime: string;
  minutes: number;
}

/** The window that ends about now: today, starting `minutes` ago on a 5-minute mark. */
export function defaultWindow(
  timeZone: string,
  now: Date = new Date(),
  minutes: number = DEFAULT_MINUTES,
): Pick<ReplayFilters, "date" | "startTime"> {
  const date = regionToday(timeZone, now);
  const from = new Date(now.getTime() - minutes * 60_000);
  if (toRegionDate(from, timeZone) !== date) {
    return { date, startTime: "00:00" };
  }
  const [hours = "00", mins = "00"] = toRegionTime(from, timeZone).split(":");
  const rounded = Math.floor(Number(mins) / 5) * 5;
  return { date, startTime: `${hours}:${String(rounded).padStart(2, "0")}` };
}

/** The filters in the URL; missing or malformed values get the defaults. */
export function readReplayFilters(
  params: URLSearchParams,
  timeZone: string,
  now: Date = new Date(),
): ReplayFilters {
  const asked = Number(params.get("minutes"));
  const minutes = (REPLAY_WINDOWS as readonly number[]).includes(asked) ? asked : DEFAULT_MINUTES;
  const fallback = defaultWindow(timeZone, now, minutes);
  const date = params.get("date") ?? "";
  const startTime = params.get("start_time") ?? "";
  return {
    operatorId: params.get("operator_id") || undefined,
    vehicleId: params.get("vehicle_id") || undefined,
    date: DATE.test(date) ? date : fallback.date,
    startTime: TIME.test(startTime) ? startTime : fallback.startTime,
    minutes,
  };
}

/** The URL parameters for the filters (what Search writes; empty filters are left out). */
export function replaySearch(filters: ReplayFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.operatorId) {
    params.set("operator_id", filters.operatorId);
  }
  if (filters.vehicleId) {
    params.set("vehicle_id", filters.vehicleId);
  }
  params.set("date", filters.date);
  params.set("start_time", filters.startTime);
  params.set("minutes", String(filters.minutes));
  return params;
}

/** The API query for the filters; null until a vehicle is chosen. */
export function replayQuery(filters: ReplayFilters): TripReplayQuery | null {
  if (!filters.vehicleId) {
    return null;
  }
  return {
    vehicle_id: filters.vehicleId,
    date: filters.date,
    start_time: filters.startTime,
    minutes: filters.minutes,
  };
}

/** Where the route icon of a trip in the list leads: that vehicle from the trip's start. */
export function replayLink(trip: Trip, timeZone: string): string {
  const search = replaySearch({
    operatorId: trip.operator_id,
    vehicleId: trip.vehicle_id,
    date: toRegionDate(trip.started_at, timeZone),
    startTime: toRegionTime(trip.started_at, timeZone),
    minutes: DEFAULT_MINUTES,
  });
  return `${REPLAY_PATH}?${search.toString()}`;
}

/** The event types of the timeline (FR-OPS-07; the server sends only these). */
export const TIMELINE_TYPES = [
  "vehicle_arrived",
  "passenger_boarded",
  "passenger_alighted",
  "vehicle_departed",
] as const satisfies readonly LiveEvent["type"][];
export type TimelineType = (typeof TIMELINE_TYPES)[number];

export function isTimelineType(type: LiveEvent["type"]): type is TimelineType {
  return (TIMELINE_TYPES as readonly string[]).includes(type);
}

/** Chip colours of the timeline's event types. */
export const TIMELINE_TONES: Record<TimelineType, ChipTone> = {
  vehicle_arrived: "neutral",
  passenger_boarded: "positive",
  passenger_alighted: "caution",
  vehicle_departed: "neutral",
};

export interface StopVisit {
  stop: Stop;
  /** When the vehicle first reached the stop in the window. */
  ts: string;
}

/** The stops the vehicle was at in the window, each once, in order (the map's markers). */
export function stopVisits(
  events: readonly LiveEvent[],
  stopsById: ReadonlyMap<string, Stop>,
): StopVisit[] {
  const visits = new Map<string, StopVisit>();
  for (const event of events) {
    const stop = event.stop_id ? stopsById.get(event.stop_id) : undefined;
    if (stop && !visits.has(stop.id)) {
      visits.set(stop.id, { stop, ts: event.ts });
    }
  }
  return [...visits.values()];
}

/** The drivers of the window by name, in the order they drove (from the trips' labels). */
export function driverNames(replay: Pick<TripReplay, "driver_ids" | "trips">): string[] {
  return replay.driver_ids.map(
    (id) => replay.trips.find((trip) => trip.driver_id === id)?.driver_name ?? id,
  );
}

// ---------------------------------------------------------------- playback (FR-OPS-09)

/** The playback speeds offered: 1x is real time. */
export const PLAYBACK_SPEEDS = [1, 2, 4, 8, 16] as const;
export type PlaybackSpeed = (typeof PLAYBACK_SPEEDS)[number];

/** Where the vehicle was at one moment of the replay, and where it was heading. */
export interface PlaybackPoint {
  position: LatLngTuple;
  headingDeg: number;
}

/** Compass bearing from `a` to `b` in degrees (0 = north, 90 = east). */
function bearingDeg(a: TimedPoint, b: TimedPoint): number {
  const rad = Math.PI / 180;
  const y = Math.sin((b.lng - a.lng) * rad) * Math.cos(b.lat * rad);
  const x =
    Math.cos(a.lat * rad) * Math.sin(b.lat * rad) -
    Math.sin(a.lat * rad) * Math.cos(b.lat * rad) * Math.cos((b.lng - a.lng) * rad);
  return (Math.atan2(y, x) / rad + 360) % 360;
}

/**
 * The vehicle's place at `at` (epoch milliseconds) on the replay's path: on the straight line
 * between the two path points around that moment, in proportion to the time. Before the first
 * point it is at the first, after the last at the last, and between two trips it waits where
 * the first one ended. The heading is the direction of the stretch it is on (or last drove).
 * Null when the path is empty.
 */
export function positionAt(path: readonly TimedPoint[], at: number): PlaybackPoint | null {
  const first = path[0];
  if (!first) {
    return null;
  }
  let heading = 0;
  for (let index = 1; index < path.length; index += 1) {
    const from = path[index - 1] as TimedPoint;
    const to = path[index] as TimedPoint;
    const moves = from.lat !== to.lat || from.lng !== to.lng;
    const fromMs = Date.parse(from.ts);
    const toMs = Date.parse(to.ts);
    if (at < toMs) {
      if (at <= fromMs) {
        return { position: [from.lat, from.lng], headingDeg: heading };
      }
      const share = (at - fromMs) / (toMs - fromMs);
      return {
        position: [from.lat + (to.lat - from.lat) * share, from.lng + (to.lng - from.lng) * share],
        headingDeg: moves ? bearingDeg(from, to) : heading,
      };
    }
    if (moves) {
      heading = bearingDeg(from, to);
    }
  }
  const last = path[path.length - 1] as TimedPoint;
  return { position: [last.lat, last.lng], headingDeg: heading };
}

/** The playhead after `elapsedMs` of real time at `speed`, never past `endMs`. */
export function advancePlayhead(
  at: number,
  elapsedMs: number,
  speed: PlaybackSpeed,
  endMs: number,
): number {
  return Math.min(endMs, at + Math.max(0, elapsedMs) * speed);
}
