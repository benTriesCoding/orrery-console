// Road paths for the Routes layer (FR-DASH-02, D-191). The live state names each vehicle's
// planned stops; GET /live/routes gives the way it will drive through them along the roads,
// from where it was when asked. A path is asked for once per vehicle and planned route,
// kept, and trimmed to the vehicle's current position as it moves. Until a path arrives, or
// when the provider cannot give paths (capability route_paths), the layer draws straight
// lines between the stops as before.
import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { VehicleLiveState } from "../api/types";
import type { LatLngTuple } from "./derive";
import { decodePolyline } from "./polyline";

export interface RoutePath {
  /** routeKey() of the planned stops the path was made for. */
  key: string;
  points: LatLngTuple[];
}

/** A path counts as the vehicle's current one only while its planned stops are the same. */
export function routeKey(plannedStopIds: readonly string[] | undefined): string {
  return (plannedStopIds ?? []).join(">");
}

/** Ask again for the same route no sooner than this (a failed or crossed request). */
export const RETRY_MS = 5_000;

/** Vehicles per request, so that the address stays short (IDs are 36 characters). */
export const BATCH = 50;

/** Metres between two nearby points (flat-earth approximation, fine over a few km). */
function metres(a: LatLngTuple, b: LatLngTuple): number {
  const k = Math.cos((a[0] * Math.PI) / 180);
  const dLat = (b[0] - a[0]) * 111_195;
  const dLng = (b[1] - a[1]) * 111_195 * k;
  return Math.hypot(dLat, dLng);
}

/** Distance in metres from p to the segment a-b. */
function toSegment(p: LatLngTuple, a: LatLngTuple, b: LatLngTuple): number {
  const k = Math.cos((a[0] * Math.PI) / 180);
  const ax = a[1] * k;
  const bx = b[1] * k;
  const px = p[1] * k;
  const dx = bx - ax;
  const dy = b[0] - a[0];
  const length2 = dx * dx + dy * dy;
  const t =
    length2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (p[0] - a[0]) * dy) / length2));
  return metres(p, [a[0] + t * dy, (ax + t * dx) / k]);
}

/** Close enough to the path to be on it (positions are rounded to about 1 m). */
const ON_PATH_M = 15;

/**
 * The part of `path` still ahead of a vehicle at `position`: the position, then every point
 * after the first piece of the path the vehicle is on (or, if it is on none, the nearest).
 * The first close piece wins, so a path that comes back past the same place is not cut short.
 */
export function trimToPosition(path: readonly LatLngTuple[], position: LatLngTuple): LatLngTuple[] {
  if (path.length < 2) {
    return [position, ...path];
  }
  let best = 0;
  let bestDistance = Infinity;
  for (let piece = 0; piece < path.length - 1; piece++) {
    const distance = toSegment(position, path[piece]!, path[piece + 1]!);
    if (distance <= ON_PATH_M) {
      best = piece;
      break;
    }
    if (distance < bestDistance) {
      best = piece;
      bestDistance = distance;
    }
  }
  return [position, ...path.slice(best + 1)];
}

/**
 * The road paths of the given vehicles' planned routes, by vehicle ID. Asks the API only for
 * vehicles whose route has no path yet (BATCH at a time), and never twice for the same route
 * within RETRY_MS. A vehicle the answer leaves out (not simulated) is not asked for again
 * until its route changes. A failed request leaves the straight lines.
 */
export function useRoutePaths(
  regionId: string,
  states: readonly VehicleLiveState[],
  enabled: boolean,
): ReadonlyMap<string, RoutePath> {
  const [paths, setPaths] = useState<{ regionId: string; byVehicle: Map<string, RoutePath> }>(
    () => ({ regionId, byVehicle: new Map() }),
  );
  const asked = useRef(new Map<string, { key: string; at: number }>());
  const known = useRef({ regionId, keys: new Map<string, string>() });

  // One string for the routes wanted now, so the effect runs only when a route changes.
  const wanted = states
    .filter((state) => (state.planned_stop_ids ?? []).length > 0)
    .map((state) => `${state.vehicle_id}=${routeKey(state.planned_stop_ids)}`)
    .join("|");

  useEffect(() => {
    if (!enabled || wanted === "") {
      return;
    }
    if (known.current.regionId !== regionId) {
      known.current = { regionId, keys: new Map() };
      asked.current.clear();
    }
    const now = Date.now();
    const missing: { vehicleId: string; key: string }[] = [];
    for (const item of wanted.split("|")) {
      const [vehicleId = "", key = ""] = item.split("=");
      const before = asked.current.get(vehicleId);
      if (known.current.keys.get(vehicleId) === key) {
        continue;
      }
      if (before && before.key === key && now - before.at < RETRY_MS) {
        continue;
      }
      asked.current.set(vehicleId, { key, at: now });
      missing.push({ vehicleId, key });
    }
    for (let start = 0; start < missing.length; start += BATCH) {
      const batch = missing.slice(start, start + BATCH);
      api
        .GET("/api/v1/live/routes", {
          params: {
            query: { region_id: regionId, vehicle_id: batch.map((item) => item.vehicleId) },
          },
        })
        .then(({ data }) => {
          if (!data || known.current.regionId !== regionId) {
            return; // failed, or the user switched region meanwhile
          }
          for (const item of batch) {
            known.current.keys.set(item.vehicleId, item.key); // answered, path or not
          }
          for (const route of data) {
            known.current.keys.set(route.vehicle_id, routeKey(route.planned_stop_ids));
          }
          setPaths((previous) => {
            const byVehicle =
              previous.regionId === regionId ? new Map(previous.byVehicle) : new Map();
            for (const route of data) {
              byVehicle.set(route.vehicle_id, {
                key: routeKey(route.planned_stop_ids),
                points: decodePolyline(route.path),
              });
            }
            return { regionId, byVehicle };
          });
        })
        .catch(() => {
          // Network trouble: the straight lines stay; the route is asked again later.
        });
    }
  }, [enabled, regionId, wanted]);

  return paths.regionId === regionId ? paths.byVehicle : EMPTY;
}

const EMPTY: ReadonlyMap<string, RoutePath> = new Map();
