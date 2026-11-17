// Choosing a call's stops on the map (FR-CS-02): the switch says which field a click fills
// (pickup or drop-off); the map shows the stops that field may take, with the current
// choice ringed.
import { Flex, Segmented, Typography } from "antd";
import { useState } from "react";

import type { Region, Stop } from "../../api/types";
import { MapView } from "../../components/MapView";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { FocusLayer } from "../../map/layers/FocusLayer";
import { StopsLayer } from "../../map/layers/StopsLayer";

export type StopField = "pickup_stop_id" | "dropoff_stop_id";

interface StopPickerProps {
  region: Region;
  /** The stops each field may take. */
  choices: Record<StopField, Stop[]>;
  values: Record<StopField, string | undefined>;
  onPick: (field: StopField, stop: Stop) => void;
}

export function StopPicker({ region, choices, values, onPick }: StopPickerProps) {
  const { t, i18n } = useT();
  const [field, setField] = useState<StopField>("pickup_stop_id");
  const chosen = choices[field].find((stop) => stop.id === values[field]);

  return (
    <Flex vertical gap={8}>
      <Flex gap={8} align="center" wrap>
        <Typography.Text>{t("support:call.mapPick.label")}</Typography.Text>
        <Segmented<StopField>
          value={field}
          onChange={setField}
          options={[
            { value: "pickup_stop_id", label: t("support:call.mapPick.pickup") },
            { value: "dropoff_stop_id", label: t("support:call.mapPick.dropoff") },
          ]}
        />
      </Flex>
      <div style={{ height: 260 }}>
        <MapView viewport={regionViewport(region)} label={t("support:call.mapPick.mapLabel")}>
          <StopsLayer
            stops={choices[field]}
            locale={i18n.language}
            fallbackLocale={region.default_locale}
            onSelect={(stop) => {
              onPick(field, stop);
              if (field === "pickup_stop_id") {
                setField("dropoff_stop_id"); // the usual order: pickup, then drop-off
              }
            }}
          />
          <FocusLayer
            focus={
              chosen
                ? {
                    position: [chosen.lat, chosen.lng],
                    label: `${chosen.code} · ${localizedText(chosen.name, i18n.language, region.default_locale)}`,
                  }
                : null
            }
          />
        </MapView>
      </div>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {t("support:call.mapPick.hint")}
      </Typography.Text>
    </Flex>
  );
}
