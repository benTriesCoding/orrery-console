// Planned routes (FR-DASH-02 "Routes"): for each chosen vehicle, a dashed line from where it
// is now through its upcoming stops, in the vehicle's status colour. Along the roads when the
// road path of its current route has arrived (routePaths.ts, D-191); otherwise, and for a
// provider without road paths, straight lines between the stops.
import { Polyline } from "react-leaflet";

import type { Stop, VehicleLiveState } from "../../api/types";
import { plannedRoute } from "../derive";
import { routeKey, trimToPosition, type RoutePath } from "../routePaths";
import { VEHICLE_COLORS } from "../style";

interface RoutesLayerProps {
  states: VehicleLiveState[];
  stopsById: ReadonlyMap<string, Stop>;
  /** Road paths by vehicle ID (useRoutePaths); a path counts only for the same route. */
  roadPaths?: ReadonlyMap<string, RoutePath>;
}

export function RoutesLayer({ states, stopsById, roadPaths }: RoutesLayerProps) {
  return (
    <>
      {states.map((state) => {
        const road = roadPaths?.get(state.vehicle_id);
        const route =
          road && road.key === routeKey(state.planned_stop_ids) && road.points.length > 1
            ? trimToPosition(road.points, [state.lat, state.lng])
            : plannedRoute(state, stopsById);
        return route.length < 2 ? null : (
          <Polyline
            key={state.vehicle_id}
            positions={route}
            interactive={false}
            pathOptions={{
              color: VEHICLE_COLORS[state.status],
              weight: 3,
              opacity: 0.75,
              dashArray: "8 6",
            }}
          />
        );
      })}
    </>
  );
}
