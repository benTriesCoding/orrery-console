// The polygon of a service area in its drawer (FR-MAP-03): a map to draw a new outline or
// change one (PolygonEditor), with the number of corners, Undo and Clear. The region's other
// areas are drawn faintly for orientation.
//
// Undo steps back through every change made here (a corner added, inserted, moved or
// removed, or Clear), most recent first, so it never removes a different corner than the
// one just added (D-184). A new value from outside (another area opened) starts afresh.
//
// An area made of several parts or with holes cannot be drawn here; it is shown as it is,
// and its shape is changed by importing a GeoJSON file.
import { Button, Flex, Typography } from "antd";
import { latLngBounds } from "leaflet";
import { useEffect, useRef, useState } from "react";
import { useMap } from "react-leaflet";

import type { AreaGeometry, Region, ServiceArea } from "../../api/types";
import { MapView } from "../../components/MapView";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { areaPositions } from "../../map/derive";
import { ServiceAreasLayer } from "../../map/layers/ServiceAreasLayer";
import type { Outline } from "../../map/outline";
import { PolygonEditor } from "../../map/PolygonEditor";
import { geometryOf, outlineOf } from "./areaForm";

const MAP_HEIGHT = 360;

/** Fits the map to the area once, when the drawer opens with it. */
function FitOnce({ geometry }: { geometry: AreaGeometry | undefined }) {
  const map = useMap();
  useEffect(() => {
    const points = geometry ? areaPositions(geometry).flat(2) : [];
    if (points.length > 0) {
      map.fitBounds(latLngBounds(points), { padding: [24, 24], maxZoom: 16 });
    }
    // Only when the map first shows the area; drawing must not move the map.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, see above
  }, [map]);
  return null;
}

interface AreaShapeFieldProps {
  value?: AreaGeometry;
  onChange?: (geometry: AreaGeometry | undefined) => void;
  region: Region;
  /** The region's other areas, drawn faintly. */
  others: ServiceArea[];
  disabled?: boolean;
}

export function AreaShapeField({
  value,
  onChange,
  region,
  others,
  disabled = false,
}: AreaShapeFieldProps) {
  const { t } = useT();
  const outline = outlineOf(value);
  const editable = !disabled && outline !== null;
  const corners = outline?.length ?? 0;
  const context = others.map((area) => ({ ...area, kind: "other" as const }));
  // The outlines before each change made here, the latest last.
  const [history, setHistory] = useState<Outline[]>([]);
  const emitted = useRef(value);
  useEffect(() => {
    if (value !== emitted.current) {
      emitted.current = value; // changed from outside: nothing here to undo
      setHistory([]);
    }
  }, [value]);

  const emit = (next: AreaGeometry | undefined) => {
    emitted.current = next;
    onChange?.(next);
  };
  const change = (next: AreaGeometry | undefined) => {
    setHistory((past) => [...past, outline ?? []]);
    emit(next);
  };
  const undo = () => {
    const previous = history[history.length - 1];
    if (previous) {
      setHistory((past) => past.slice(0, -1));
      emit(geometryOf(previous));
    }
  };

  return (
    <Flex vertical gap={8}>
      {editable && (
        <Flex align="center" gap={8} wrap>
          <Typography.Text>{t("map:areas.shape.corners", { count: corners })}</Typography.Text>
          <Button size="small" disabled={history.length === 0} onClick={undo}>
            {t("map:areas.shape.undo")}
          </Button>
          <Button size="small" disabled={corners === 0} onClick={() => change(undefined)}>
            {t("map:areas.shape.clear")}
          </Button>
        </Flex>
      )}
      <div style={{ height: MAP_HEIGHT }}>
        <MapView viewport={regionViewport(region)} label={t("map:areas.shape.mapLabel")}>
          <FitOnce geometry={value} />
          <ServiceAreasLayer areas={context} />
          {outline !== null ? (
            <PolygonEditor
              outline={outline}
              onChange={(next) => change(geometryOf(next))}
              disabled={!editable}
              cornerLabel={(n) => t("map:areas.shape.corner", { n })}
              midpointLabel={(n) => t("map:areas.shape.midpoint", { n })}
            />
          ) : (
            value && (
              <ServiceAreasLayer
                areas={[{ id: "shape", kind: "boundary", visible_on_map: true, geometry: value }]}
              />
            )
          )}
        </MapView>
      </div>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {outline === null
          ? t("map:areas.shape.notEditable")
          : editable
            ? t("map:areas.shape.hint")
            : null}
      </Typography.Text>
    </Flex>
  );
}
