// The vehicle during trip playback (FR-OPS-09): an arrow at the playhead's place on the path,
// pointing where the vehicle drives, labelled with its name. The marker is moved and turned as
// the playhead runs, not rebuilt. While the playback runs, the map pans whenever the vehicle
// would leave the visible area.
import type { Marker as LeafletMarker } from "leaflet";
import { useEffect, useMemo, useRef, useState } from "react";
import { Marker, useMap } from "react-leaflet";

import type { LatLngTuple } from "../derive";
import { turnVehicleIcon, vehicleIcon } from "../icons";

interface PlaybackLayerProps {
  /** The vehicle's display name, e.g. "DJ01". */
  name: string;
  position: LatLngTuple;
  headingDeg: number;
  /** Keep the vehicle in view (while playing). */
  follow: boolean;
}

export function PlaybackLayer({ name, position, headingDeg, follow }: PlaybackLayerProps) {
  const map = useMap();
  const markerRef = useRef<LeafletMarker>(null);
  const [startHeading] = useState(headingDeg);
  const icon = useMemo(() => vehicleIcon(name, "in_service", startHeading), [name, startHeading]);

  useEffect(() => {
    turnVehicleIcon(markerRef.current?.getElement(), headingDeg);
  }, [headingDeg, icon]);

  const [lat, lng] = position;
  useEffect(() => {
    if (follow && !map.getBounds().contains([lat, lng])) {
      map.panTo([lat, lng]);
    }
  }, [map, follow, lat, lng]);

  return (
    <Marker
      ref={markerRef}
      position={position}
      icon={icon}
      title={name}
      keyboard={false}
      zIndexOffset={1000}
    />
  );
}
