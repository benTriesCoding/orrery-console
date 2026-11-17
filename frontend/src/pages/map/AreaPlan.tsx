// What a service-area file does (FR-MAP-03): each area with its name, kind and whether it is
// added or updates an existing one, and all of them on a small map. Shown by the import dialog
// and by a scheduled change of service areas (FR-ADM-01).
import { Flex, Table } from "antd";
import { latLngBounds } from "leaflet";
import { useEffect } from "react";
import { useMap } from "react-leaflet";

import type { AreaImportItem, Region } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { MapView } from "../../components/MapView";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { AreaMark } from "../../map/AreaMark";
import { areaPositions } from "../../map/derive";
import { ServiceAreasLayer } from "../../map/layers/ServiceAreasLayer";

function FitToItems({ items }: { items: AreaImportItem[] }) {
  const map = useMap();
  useEffect(() => {
    const points = items.flatMap((item) => areaPositions(item.area.geometry).flat(2));
    if (points.length > 0) {
      map.fitBounds(latLngBounds(points), { padding: [16, 16], maxZoom: 15 });
    }
  }, [map, items]);
  return null;
}

export function AreaPlan({ items, region }: { items: AreaImportItem[]; region: Region }) {
  const { t, i18n } = useT();
  return (
    <>
      <Table<AreaImportItem>
        size="small"
        rowKey="index"
        pagination={false}
        scroll={{ y: 200 }}
        dataSource={items}
        columns={[
          {
            key: "no",
            title: t("list:table.no"),
            width: 64,
            render: (_value, item) => item.index + 1,
          },
          {
            key: "name",
            title: t("map:areas.field.name"),
            render: (_value, item) =>
              localizedText(item.area.name, i18n.language, region.default_locale),
          },
          {
            key: "kind",
            title: t("map:areas.field.kind"),
            render: (_value, item) => (
              <Flex align="center" gap={6}>
                <AreaMark kind={item.area.kind} />
                {t(`map:areas.kind.${item.area.kind}`)}
              </Flex>
            ),
          },
          {
            key: "action",
            title: t("map:areas.import.action"),
            render: (_value, item) => (
              <StatusChip tone={item.action === "create" ? "positive" : "caution"}>
                {t(`map:areas.import.${item.action}`)}
              </StatusChip>
            ),
          },
        ]}
      />
      <div style={{ height: 240 }}>
        <MapView viewport={regionViewport(region)} label={t("map:areas.import.mapLabel")}>
          <FitToItems items={items} />
          <ServiceAreasLayer
            areas={items.map((item) => ({
              id: String(item.index),
              kind: item.area.kind,
              visible_on_map: true,
              geometry: item.area.geometry,
            }))}
          />
        </MapView>
      </div>
    </>
  );
}
