// Every layer of the live map (FR-DASH-01/02), drawn inside <MapView>:
// service areas and stops (loaded once from the API), then from the live state the planned
// routes (along the roads when the provider gives road paths), rider badges and vehicles
// (vehicles on top), and last the stop the user searched for. Which layers and which
// vehicles show is decided by the dashboard's toolbar. Clicking a vehicle opens its popover
// (FR-DASH-04). Stops and vehicles paused by a service suspension in effect are greyed, with
// the suspension named on hover (FR-ADM-03).
import { useCallback, useMemo } from "react";

import {
  useAllStops,
  useMetaConfig,
  useServiceAreas,
  useSuspensionsInEffect,
} from "../../api/queries";
import type { Region, Stop, VehicleLiveState } from "../../api/types";
import { useT } from "../../i18n/useT";
import { useLive } from "../../live/liveContext";
import { destinations, waitingRiders } from "../../map/derive";
import { FocusLayer, type MapFocus } from "../../map/layers/FocusLayer";
import { RidersLayer } from "../../map/layers/RidersLayer";
import { RoutesLayer } from "../../map/layers/RoutesLayer";
import { ServiceAreasLayer } from "../../map/layers/ServiceAreasLayer";
import { StopsLayer } from "../../map/layers/StopsLayer";
import { VehiclesLayer } from "../../map/layers/VehiclesLayer";
import { useRoutePaths } from "../../map/routePaths";
import type { LayerVisibility } from "./layers";
import { suspendedOnMap } from "./suspended";
import { VehiclePopover } from "./VehiclePopover";

const NO_STOPS: Stop[] = [];
const NO_STATES: Record<string, VehicleLiveState> = {};

interface LiveMapLayersProps {
  region: Region;
  visible: LayerVisibility;
  /** Vehicles taken off the map in the toolbar; their planned routes are hidden too. */
  hiddenVehicleIds: ReadonlySet<string>;
  focus: MapFocus | null;
}

export function LiveMapLayers({ region, visible, hiddenVehicleIds, focus }: LiveMapLayersProps) {
  const { t, i18n } = useT();
  const { data } = useLive();
  const stops = useAllStops(region.id).data ?? NO_STOPS;
  const areas = useServiceAreas(region.id).data;
  const suspensions = useSuspensionsInEffect(region.id).data;
  const vehicles = data?.vehicles;
  const suspended = useMemo(() => {
    if (!suspensions?.length) {
      return null;
    }
    const found = suspendedOnMap(suspensions, stops, Object.keys(vehicles ?? {}));
    const line = (titles: string[]) =>
      t("dashboard:suspended", { titles: titles.join(", "), count: titles.length });
    return {
      stops: new Map([...found.stops].map(([id, titles]) => [id, line(titles)])),
      vehicles: new Map([...found.vehicles].map(([id, titles]) => [id, line(titles)])),
    };
  }, [suspensions, stops, vehicles, t]);

  const stopsById = useMemo(() => new Map(stops.map((stop) => [stop.id, stop])), [stops]);
  const calls = data?.calls;
  const waiting = useMemo(() => waitingRiders(Object.values(calls ?? {})), [calls]);
  const getOff = useMemo(() => destinations(Object.values(calls ?? {})), [calls]);
  const allStates = data?.states ?? NO_STATES;
  const shownStates = useMemo(
    () =>
      hiddenVehicleIds.size === 0
        ? allStates
        : Object.fromEntries(
            Object.entries(allStates).filter(([vehicleId]) => !hiddenVehicleIds.has(vehicleId)),
          ),
    [allStates, hiddenVehicleIds],
  );
  const shownList = useMemo(() => Object.values(shownStates), [shownStates]);
  const meta = useMetaConfig();
  const roadPaths = useRoutePaths(
    region.id,
    shownList,
    visible.routes && (meta.data?.provider.capabilities.route_paths ?? false),
  );
  const vehiclePopover = useCallback(
    (vehicleId: string) => <VehiclePopover vehicleId={vehicleId} region={region} />,
    [region],
  );

  return (
    <>
      {visible.serviceAreas && areas && <ServiceAreasLayer areas={areas} />}
      {visible.stops && (
        <StopsLayer
          stops={stops}
          locale={i18n.language}
          fallbackLocale={region.default_locale}
          suspended={suspended?.stops}
        />
      )}
      {data && visible.routes && (
        <RoutesLayer states={shownList} stopsById={stopsById} roadPaths={roadPaths} />
      )}
      {data && visible.waiting && (
        <RidersLayer kind="waiting" counts={waiting} stopsById={stopsById} />
      )}
      {data && visible.destinations && (
        <RidersLayer kind="destination" counts={getOff} stopsById={stopsById} />
      )}
      {data && visible.vehicles && (
        <VehiclesLayer
          vehicles={data.vehicles}
          states={shownStates}
          popup={vehiclePopover}
          suspended={suspended?.vehicles}
        />
      )}
      <FocusLayer focus={focus} />
    </>
  );
}
