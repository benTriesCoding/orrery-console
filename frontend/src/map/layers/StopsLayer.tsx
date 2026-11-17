// Stops on a map (FR-DASH-01, FR-MAP-06): a small marker per stop, shaped and coloured by call
// type (grey ring when inactive). Hovering shows the stop's name in the user's language,
// falling back to the region's default language (FR-MAP-09), and its code. With onSelect,
// clicking a marker selects its stop (the Stops page selects the stop's row). With
// draggableId and onMove, that one stop can be dragged to a new place (FR-MAP-07); onMove
// gets a function that puts the marker back if the move is not kept. Stops in `suspended`
// are greyed, and their tooltip adds the given line (FR-ADM-03).
import type { Marker as LeafletMarker } from "leaflet";
import { memo } from "react";
import { Marker, Tooltip } from "react-leaflet";

import type { Stop } from "../../api/types";
import { localizedText } from "../../i18n/localized";
import { stopIcon } from "../icons";
import { round } from "../outline";
import { stopKind } from "../style";

interface StopsLayerProps {
  stops: Stop[];
  locale: string;
  fallbackLocale: string;
  onSelect?: (stop: Stop) => void;
  /** The stop that can be dragged, if any. */
  draggableId?: string | null;
  onMove?: (stop: Stop, position: { lat: number; lng: number }, putBack: () => void) => void;
  /** Stops paused by a suspension in effect: stop ID -> the tooltip's extra line. */
  suspended?: ReadonlyMap<string, string>;
}

export const StopsLayer = memo(function StopsLayer({
  stops,
  locale,
  fallbackLocale,
  onSelect,
  draggableId,
  onMove,
  suspended,
}: StopsLayerProps) {
  return (
    <>
      {stops.map((stop) => {
        const draggable = onMove !== undefined && stop.id === draggableId;
        const pause = suspended?.get(stop.id);
        return (
          <Marker
            key={stop.id}
            position={[stop.lat, stop.lng]}
            icon={stopIcon(stopKind(stop), pause !== undefined)}
            keyboard={false}
            draggable={draggable}
            zIndexOffset={draggable ? 1000 : 0}
            eventHandlers={{
              ...(onSelect ? { click: () => onSelect(stop) } : {}),
              ...(draggable && onMove
                ? {
                    dragend: (event) => {
                      const marker = event.target as LeafletMarker;
                      const { lat, lng } = marker.getLatLng();
                      onMove(stop, { lat: round(lat), lng: round(lng) }, () =>
                        marker.setLatLng([stop.lat, stop.lng]),
                      );
                    },
                  }
                : {}),
            }}
          >
            <Tooltip direction="top" offset={[0, -6]}>
              {localizedText(stop.name, locale, fallbackLocale)} ({stop.code})
              {pause !== undefined && (
                <>
                  <br />
                  {pause}
                </>
              )}
            </Tooltip>
          </Marker>
        );
      })}
    </>
  );
});
