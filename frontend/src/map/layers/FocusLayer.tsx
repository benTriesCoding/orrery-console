// Marks a place the user asked for (the stop picked in the toolbar's search): a ring around
// it with its name, shown for a few seconds after the map has moved there.
import { CircleMarker, Tooltip } from "react-leaflet";

import type { LatLngTuple } from "../derive";

export interface MapFocus {
  position: LatLngTuple;
  label: string;
}

export function FocusLayer({ focus }: { focus: MapFocus | null }) {
  if (!focus) {
    return null;
  }
  return (
    <CircleMarker
      key={`${focus.position[0]},${focus.position[1]}`}
      center={focus.position}
      radius={16}
      interactive={false}
      pathOptions={{ color: "#0F766E", weight: 3, fillOpacity: 0.1 }}
    >
      <Tooltip permanent direction="top" offset={[0, -14]}>
        {focus.label}
      </Tooltip>
    </CircleMarker>
  );
}
