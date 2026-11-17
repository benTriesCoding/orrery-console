// Highlights the vehicle and stop of the event clicked in the log (FR-DASH-08): an orange
// ring around each, the vehicle's ring following it as it moves. If they are outside the
// visible map, the map moves just enough to show them (unless a vehicle is being tracked,
// which keeps the map where Track wants it). Drawn inside <MapView>.
import { latLngBounds } from "leaflet";
import { useEffect, useRef } from "react";
import { CircleMarker, useMap } from "react-leaflet";

import { useAllStops } from "../../api/queries";
import type { Region } from "../../api/types";
import { useLive } from "../../live/liveContext";
import type { LatLngTuple } from "../../map/derive";

export interface EventHighlightTarget {
  eventId: string;
  vehicleId: string | null;
  stopId: string | null;
}

/** Closest zoom used when the map has to move to show the highlighted places. */
const SHOW_ZOOM = 15;
const RING = { color: "#EA580C", weight: 3, fillOpacity: 0.12 } as const;

interface EventHighlightProps {
  target: EventHighlightTarget;
  region: Region;
  keepView: boolean;
}

export function EventHighlight({ target, region, keepView }: EventHighlightProps) {
  const map = useMap();
  const { data } = useLive();
  const stops = useAllStops(region.id).data;

  const state = target.vehicleId ? data?.states[target.vehicleId] : undefined;
  const stop = target.stopId
    ? stops?.find((candidate) => candidate.id === target.stopId)
    : undefined;
  const vehicleAt: LatLngTuple | null = state ? [state.lat, state.lng] : null;
  const stopAt: LatLngTuple | null = stop ? [stop.lat, stop.lng] : null;

  // Bring the places into view once per clicked event (not on every position update).
  const shownFor = useRef<string | null>(null);
  const [vehicleLat, vehicleLng] = vehicleAt ?? [null, null];
  const [stopLat, stopLng] = stopAt ?? [null, null];
  useEffect(() => {
    const points: LatLngTuple[] = [];
    if (vehicleLat !== null && vehicleLng !== null) {
      points.push([vehicleLat, vehicleLng]);
    }
    if (stopLat !== null && stopLng !== null) {
      points.push([stopLat, stopLng]);
    }
    if (keepView || points.length === 0 || shownFor.current === target.eventId) {
      return;
    }
    shownFor.current = target.eventId;
    const view = map.getBounds();
    if (points.every((point) => view.contains(point))) {
      return;
    }
    map.fitBounds(latLngBounds(points), {
      padding: [60, 60],
      maxZoom: Math.max(map.getZoom(), SHOW_ZOOM),
    });
  }, [map, target.eventId, keepView, vehicleLat, vehicleLng, stopLat, stopLng]);

  return (
    <>
      {stopAt && (
        <CircleMarker
          center={stopAt}
          radius={14}
          interactive={false}
          className="orrery-highlight orrery-highlight--stop"
          pathOptions={RING}
        />
      )}
      {vehicleAt && (
        <CircleMarker
          center={vehicleAt}
          radius={20}
          interactive={false}
          className="orrery-highlight orrery-highlight--vehicle"
          pathOptions={{ ...RING, dashArray: "4 4" }}
        />
      )}
    </>
  );
}
