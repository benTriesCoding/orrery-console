// Service-area polygons (FR-DASH-01, FR-MAP-02): the areas marked "visible on map", outlined
// and lightly filled by kind (boundary, green zone, restricted, other). On the live map they do
// not react to the pointer, so vehicles and stops underneath stay easy to click; a page that
// passes `label` gets a tooltip with each area's name instead.
import { memo } from "react";
import { Polygon, Tooltip } from "react-leaflet";

import type { AreaKind } from "../../api/types";
import { type AreaGeometry, areaPositions } from "../derive";
import { AREA_COLORS } from "../style";

export interface MapArea {
  id: string;
  kind: AreaKind;
  visible_on_map: boolean;
  geometry: AreaGeometry;
}

interface ServiceAreasLayerProps<A extends MapArea> {
  areas: A[];
  /** The tooltip text of an area (its name); without it the polygons ignore the pointer. */
  label?: (area: A) => string;
  /** The area drawn thicker (e.g. the one selected in a list). */
  highlightId?: string | null;
}

function AreasLayer<A extends MapArea>({ areas, label, highlightId }: ServiceAreasLayerProps<A>) {
  return (
    <>
      {areas
        .filter((area) => area.visible_on_map)
        .map((area) => {
          const { color, fillOpacity } = AREA_COLORS[area.kind];
          const highlighted = area.id === highlightId;
          const weight = area.kind === "boundary" ? 2 : 1.5;
          return (
            <Polygon
              key={area.id}
              positions={areaPositions(area.geometry)}
              interactive={label !== undefined}
              pathOptions={{
                color,
                weight: highlighted ? weight + 2 : weight,
                dashArray: area.kind === "boundary" ? "6 4" : undefined,
                fillColor: color,
                fillOpacity: highlighted ? fillOpacity + 0.12 : fillOpacity,
              }}
            >
              {label && <Tooltip sticky>{label(area)}</Tooltip>}
            </Polygon>
          );
        })}
    </>
  );
}

export const ServiceAreasLayer = memo(AreasLayer) as typeof AreasLayer;
