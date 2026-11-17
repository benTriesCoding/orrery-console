// Vehicles on the live map (FR-DASH-01, FR-DASH-03): an arrow per vehicle, coloured by status,
// pointing along its heading, labelled with its display name. Positions come from the
// WebSocket about once a second; each marker glides to its new position (map/animate.ts).
// Clicking a vehicle (or Enter on a focused one) opens its popover when the page gives one;
// the popover follows the vehicle and its content is only rendered while it is open.
// Vehicles in `suspended` are greyed and say why on hover (FR-ADM-03).
import type { Marker as LeafletMarker } from "leaflet";
import { memo, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Marker, Popup, Tooltip } from "react-leaflet";

import type { Vehicle, VehicleLiveState } from "../../api/types";
import { glideTo } from "../animate";
import type { LatLngTuple } from "../derive";
import { turnVehicleIcon, vehicleIcon } from "../icons";

/** What the popover of a vehicle shows; keep the function stable (useCallback). */
export type VehiclePopupContent = (vehicleId: string) => ReactNode;

interface VehicleMarkerProps {
  vehicle: Vehicle;
  state: VehicleLiveState;
  popup?: VehiclePopupContent;
  /** Why the vehicle is paused, if a suspension in effect pauses it. */
  suspended?: string;
}

const VehicleMarker = memo(function VehicleMarker({
  vehicle,
  state,
  popup,
  suspended,
}: VehicleMarkerProps) {
  const markerRef = useRef<LeafletMarker>(null);
  // Leaflet keeps the position from here on; React only hands it the first one.
  const [startPosition] = useState<LatLngTuple>(() => [state.lat, state.lng]);
  const [startHeading] = useState(state.heading_deg);
  const icon = useMemo(
    () => vehicleIcon(vehicle.display_name, state.status, startHeading, suspended !== undefined),
    [vehicle.display_name, state.status, startHeading, suspended],
  );

  useEffect(() => {
    const marker = markerRef.current;
    return marker ? glideTo(marker, [state.lat, state.lng]) : undefined;
  }, [state.lat, state.lng]);

  useEffect(() => {
    turnVehicleIcon(markerRef.current?.getElement(), state.heading_deg);
  }, [state.heading_deg, icon]);

  return (
    <Marker
      ref={markerRef}
      position={startPosition}
      icon={icon}
      title={vehicle.display_name}
      zIndexOffset={1000}
    >
      {suspended !== undefined && (
        <Tooltip direction="top" offset={[0, -10]}>
          {vehicle.display_name}
          <br />
          {suspended}
        </Tooltip>
      )}
      {popup && (
        <Popup minWidth={240} offset={[0, -8]}>
          {popup(vehicle.id)}
        </Popup>
      )}
    </Marker>
  );
});

interface VehiclesLayerProps {
  vehicles: Record<string, Vehicle>;
  states: Record<string, VehicleLiveState>;
  popup?: VehiclePopupContent;
  /** Vehicles paused by a suspension in effect: vehicle ID -> why (FR-ADM-03). */
  suspended?: ReadonlyMap<string, string>;
}

export function VehiclesLayer({ vehicles, states, popup, suspended }: VehiclesLayerProps) {
  return (
    <>
      {Object.values(states).map((state) => {
        const vehicle = vehicles[state.vehicle_id];
        return vehicle ? (
          <VehicleMarker
            key={state.vehicle_id}
            vehicle={vehicle}
            state={state}
            popup={popup}
            suspended={suspended?.get(state.vehicle_id)}
          />
        ) : null;
      })}
    </>
  );
}
