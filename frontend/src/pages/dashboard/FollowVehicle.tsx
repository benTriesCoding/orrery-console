// Track (FR-DASH-06): keeps the map centred on one vehicle. Drawn inside <MapView>; renders
// nothing. Starting centres the map on the vehicle (zooming in to street level if needed);
// then every position update pans the map with it, gliding like the marker does. Dragging
// the map, or the vehicle leaving the live data, stops the tracking.
import { useEffect, useRef } from "react";
import { useMap } from "react-leaflet";

import { useLive } from "../../live/liveContext";
import { MOVE_MS, prefersReducedMotion } from "../../map/animate";

/** Zoom used when tracking starts, unless the map is already closer. */
const TRACK_ZOOM = 16;

interface FollowVehicleProps {
  vehicleId: string;
  onStop: () => void;
}

export function FollowVehicle({ vehicleId, onStop }: FollowVehicleProps) {
  const map = useMap();
  const { data } = useLive();
  const state = data?.states[vehicleId];
  const lat = state?.lat;
  const lng = state?.lng;
  const started = useRef<string | null>(null);

  useEffect(() => {
    map.on("dragstart", onStop);
    return () => {
      map.off("dragstart", onStop);
    };
  }, [map, onStop]);

  useEffect(() => {
    if (lat === undefined || lng === undefined) {
      onStop();
      return;
    }
    if (started.current !== vehicleId) {
      started.current = vehicleId;
      map.setView([lat, lng], Math.max(map.getZoom(), TRACK_ZOOM), { animate: false });
      return;
    }
    const animate = !prefersReducedMotion();
    map.panTo([lat, lng], { animate, duration: MOVE_MS / 1000, easeLinearity: 1 });
  }, [map, vehicleId, lat, lng, onStop]);

  return null;
}
