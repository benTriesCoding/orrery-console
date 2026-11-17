// What the live map greys while service is suspended (FR-ADM-03): the stops and vehicles the
// suspensions in effect pause, each with the suspensions' titles for its tooltip. The whole
// region pauses every stop and vehicle; a service area pauses the stops in it.
import type { ServiceSuspension, Stop } from "../../api/types";

export interface Suspended {
  stops: Map<string, string[]>;
  vehicles: Map<string, string[]>;
}

export function suspendedOnMap(
  suspensions: readonly ServiceSuspension[],
  stops: readonly Stop[],
  vehicleIds: readonly string[],
): Suspended {
  const result: Suspended = { stops: new Map(), vehicles: new Map() };
  const add = (map: Map<string, string[]>, id: string, title: string) => {
    const titles = map.get(id) ?? [];
    if (!titles.includes(title)) {
      map.set(id, [...titles, title]);
    }
  };
  for (const suspension of suspensions) {
    const targets = new Set(suspension.target_ids ?? []);
    const whole = suspension.scope_type === "region";
    for (const stop of stops) {
      const byArea =
        suspension.scope_type === "service_area" &&
        stop.service_area_id != null &&
        targets.has(stop.service_area_id);
      if (whole || byArea || (suspension.scope_type === "stop" && targets.has(stop.id))) {
        add(result.stops, stop.id, suspension.title);
      }
    }
    for (const vehicleId of vehicleIds) {
      if (whole || (suspension.scope_type === "vehicle" && targets.has(vehicleId))) {
        add(result.vehicles, vehicleId, suspension.title);
      }
    }
  }
  return result;
}
