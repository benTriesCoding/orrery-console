// The trip replay on the map (FR-OPS-08): the path the vehicle travelled in the window and
// the stops it was at, each labelled with the time it got there. When a new replay arrives,
// the map zooms to show all of it.
import { latLngBounds } from "leaflet";
import { useEffect } from "react";
import { Marker, Polyline, Tooltip, useMap } from "react-leaflet";

import type { TimedPoint } from "../../api/types";
import type { LatLngTuple } from "../derive";
import { replayStopIcon } from "../icons";
import { REPLAY_COLOR } from "../style";

export interface ReplayStop {
  id: string;
  position: LatLngTuple;
  /** The arrival time shown on the marker, e.g. "09:42". */
  time: string;
  /** Shown on hover: the stop's name and code. */
  label: string;
}

interface ReplayLayerProps {
  path: readonly TimedPoint[];
  stops: readonly ReplayStop[];
  /** Changes when another replay is shown (vehicle or window); the map then fits it. */
  fitKey: string;
}

/** Zoom no closer than this when fitting a short path. */
const FIT_MAX_ZOOM = 16;

export function ReplayLayer({ path, stops, fitKey }: ReplayLayerProps) {
  const map = useMap();
  const positions: LatLngTuple[] = path.map((point) => [point.lat, point.lng]);
  const points = positions.length > 0 ? positions : stops.map((stop) => stop.position);

  useEffect(() => {
    if (points.length > 0) {
      map.fitBounds(latLngBounds(points), { padding: [40, 40], maxZoom: FIT_MAX_ZOOM });
    }
    // Fit once per replay, not on every render: the user may pan and zoom afterwards.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per replay, see above
  }, [map, fitKey]);

  return (
    <>
      {positions.length >= 2 && (
        <Polyline
          positions={positions}
          interactive={false}
          pathOptions={{ color: REPLAY_COLOR, weight: 4, opacity: 0.85 }}
        />
      )}
      {stops.map((stop) => (
        <Marker
          key={stop.id}
          position={stop.position}
          icon={replayStopIcon(stop.time)}
          keyboard={false}
        >
          <Tooltip direction="top" offset={[0, -18]}>
            {stop.label}
          </Tooltip>
        </Marker>
      ))}
    </>
  );
}
