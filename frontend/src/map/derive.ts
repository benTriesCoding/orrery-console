// What the live layers show, worked out from the live state (pure functions, easy to test):
// - waiting riders per stop: open calls not yet picked up, by pickup stop (party sizes added);
// - destinations: calls on board, by drop-off stop;
// - a vehicle's planned route: its position, then its upcoming stops in order;
// - service-area outlines: GeoJSON [lng, lat] turned into Leaflet's [lat, lng].
import type { AreaGeometry, Call, CallStatus, Stop, VehicleLiveState } from "../api/types";

export type LatLngTuple = [lat: number, lng: number];

const WAITING: ReadonlySet<CallStatus> = new Set(["requested", "assigned", "waiting_pickup"]);

function ridersBy(
  calls: Iterable<Call>,
  keep: (call: Call) => boolean,
  stopOf: (call: Call) => string,
) {
  const riders = new Map<string, number>();
  for (const call of calls) {
    if (keep(call)) {
      const stopId = stopOf(call);
      riders.set(stopId, (riders.get(stopId) ?? 0) + call.party_size);
    }
  }
  return riders;
}

/** Stop ID -> riders waiting there to be picked up. */
export function waitingRiders(calls: Iterable<Call>): Map<string, number> {
  return ridersBy(
    calls,
    (call) => WAITING.has(call.status),
    (call) => call.pickup_stop_id,
  );
}

/** Stop ID -> riders on board who will get off there. */
export function destinations(calls: Iterable<Call>): Map<string, number> {
  return ridersBy(
    calls,
    (call) => call.status === "on_board",
    (call) => call.dropoff_stop_id,
  );
}

/** The vehicle's position followed by its planned stops; unknown stops are skipped. */
export function plannedRoute(
  state: VehicleLiveState,
  stopsById: ReadonlyMap<string, Pick<Stop, "lat" | "lng">>,
): LatLngTuple[] {
  const route: LatLngTuple[] = [[state.lat, state.lng]];
  for (const stopId of state.planned_stop_ids ?? []) {
    const stop = stopsById.get(stopId);
    if (stop) {
      route.push([stop.lat, stop.lng]);
    }
  }
  return route;
}

/** GeoJSON polygon geometry, as the API returns it ([lng, lat] positions). */
export type { AreaGeometry };

/** Leaflet polygon positions: one list of rings per polygon. */
export function areaPositions(geometry: AreaGeometry): LatLngTuple[][][] {
  const polygons = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  return polygons.map((rings) =>
    rings.map((ring) => ring.map(([lng = 0, lat = 0]) => [lat, lng] as LatLngTuple)),
  );
}
