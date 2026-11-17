// Rider counts beside stops (FR-DASH-01): an orange badge above a stop with the riders waiting
// there, a purple badge below a stop with the riders on board who will get off there.
import { Marker } from "react-leaflet";

import type { Stop } from "../../api/types";
import { useT } from "../../i18n/useT";
import { badgeIcon } from "../icons";

interface RidersLayerProps {
  kind: "waiting" | "destination";
  /** Stop ID -> number of riders. */
  counts: ReadonlyMap<string, number>;
  stopsById: ReadonlyMap<string, Stop>;
}

export function RidersLayer({ kind, counts, stopsById }: RidersLayerProps) {
  const { t } = useT();
  return (
    <>
      {[...counts].map(([stopId, count]) => {
        const stop = stopsById.get(stopId);
        if (!stop) {
          return null;
        }
        return (
          <Marker
            key={stopId}
            position={[stop.lat, stop.lng]}
            icon={badgeIcon(kind, count)}
            title={t(`dashboard:riders.${kind}`, { count })}
            keyboard={false}
            zIndexOffset={500}
          />
        );
      })}
    </>
  );
}
