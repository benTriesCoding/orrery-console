// The live map's toolbar (FR-DASH-02), above the map:
// - "Find a stop": type a stop's code or name (in any of its languages) and pick it; the map
//   moves there and marks it. Only the region's stops are searched — no outside address
//   service is called, so nothing leaves the console;
// - layer checkboxes: service area, stops, vehicles, waiting riders, destinations, routes;
// - "Vehicles shown": pick which vehicles appear (all by default, new vehicles too);
// - the live connection indicator on the right (FR-DASH-09).
import { Checkbox, Flex, Select } from "antd";
import { useMemo } from "react";

import { useAllStops } from "../../api/queries";
import type { Region, Stop } from "../../api/types";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { ConnectionIndicator } from "../../live/ConnectionStatus";
import { useLive } from "../../live/liveContext";
import { LAYER_KEYS, type LayerKey, type LayerVisibility } from "./layers";

interface StopOption {
  value: string;
  label: string;
  /** Code and every name in lower case, for matching what the user types. */
  search: string;
}

function stopOptions(stops: Stop[], locale: string, fallbackLocale: string): StopOption[] {
  return stops
    .map((stop) => ({
      value: stop.id,
      label: `${stop.code} · ${localizedText(stop.name, locale, fallbackLocale)}`,
      search: [stop.code, ...Object.values(stop.name)].join(" ").toLowerCase(),
    }))
    .sort((a, b) => a.label.localeCompare(b.label, locale));
}

interface DashboardToolbarProps {
  region: Region;
  visible: LayerVisibility;
  onVisibleChange: (visible: LayerVisibility) => void;
  hiddenVehicleIds: ReadonlySet<string>;
  onHiddenVehiclesChange: (hidden: ReadonlySet<string>) => void;
  onFindStop: (stop: Stop) => void;
}

export function DashboardToolbar({
  region,
  visible,
  onVisibleChange,
  hiddenVehicleIds,
  onHiddenVehiclesChange,
  onFindStop,
}: DashboardToolbarProps) {
  const { t, i18n } = useT();
  const { data } = useLive();
  const stops = useAllStops(region.id).data;

  const options = useMemo(
    () => stopOptions(stops ?? [], i18n.language, region.default_locale),
    [stops, i18n.language, region.default_locale],
  );
  const vehicles = data?.vehicles;
  const vehicleOptions = useMemo(
    () =>
      Object.values(vehicles ?? {})
        .map((vehicle) => ({ value: vehicle.id, label: vehicle.display_name }))
        .sort((a, b) => a.label.localeCompare(b.label, i18n.language)),
    [vehicles, i18n.language],
  );
  const shownVehicleIds = vehicleOptions
    .map((option) => option.value)
    .filter((id) => !hiddenVehicleIds.has(id));

  const findStop = (stopId: string) => {
    const stop = stops?.find((candidate) => candidate.id === stopId);
    if (stop) {
      onFindStop(stop);
    }
  };

  const showVehicles = (shownIds: string[]) => {
    const shown = new Set(shownIds);
    onHiddenVehiclesChange(
      new Set(vehicleOptions.map((option) => option.value).filter((id) => !shown.has(id))),
    );
  };

  const showLayers = (keys: LayerKey[]) => {
    const on = new Set(keys);
    onVisibleChange(
      Object.fromEntries(LAYER_KEYS.map((key) => [key, on.has(key)])) as unknown as LayerVisibility,
    );
  };

  return (
    <Flex wrap gap="small" align="center">
      <Select<string, StopOption>
        showSearch
        allowClear
        aria-label={t("dashboard:toolbar.search")}
        placeholder={t("dashboard:toolbar.search")}
        notFoundContent={t("dashboard:toolbar.noMatch")}
        options={options}
        filterOption={(input, option) =>
          option ? option.search.includes(input.trim().toLowerCase()) : false
        }
        onSelect={findStop}
        loading={!stops}
        style={{ width: 240 }}
      />
      <Checkbox.Group<LayerKey>
        aria-label={t("dashboard:toolbar.layers")}
        value={LAYER_KEYS.filter((key) => visible[key])}
        onChange={showLayers}
        options={LAYER_KEYS.map((key) => ({
          value: key,
          label: t(`dashboard:toolbar.layer.${key}`),
        }))}
      />
      <Select<string[]>
        mode="multiple"
        aria-label={t("dashboard:toolbar.vehicles")}
        placeholder={t("dashboard:toolbar.vehiclesNone")}
        options={vehicleOptions}
        value={shownVehicleIds}
        onChange={showVehicles}
        disabled={vehicleOptions.length === 0}
        maxTagCount={0}
        maxTagPlaceholder={() =>
          t("dashboard:toolbar.vehiclesCount", {
            shown: shownVehicleIds.length,
            total: vehicleOptions.length,
          })
        }
        optionFilterProp="label"
        style={{ minWidth: 190 }}
        popupMatchSelectWidth={false}
      />
      <Flex style={{ marginInlineStart: "auto" }}>
        <ConnectionIndicator />
      </Flex>
    </Flex>
  );
}
