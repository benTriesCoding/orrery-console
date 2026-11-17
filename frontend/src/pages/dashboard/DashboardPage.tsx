// The live dashboard (Home, FR-DASH-01..09): the map of the current region with live data.
// It opens the live connection for the region (LiveProvider) while it is shown and closes it
// when the user leaves the page.
//
// Layout: the page fills the window below the header and page title. The toolbar sits on
// top; below it the map takes all the width left by the panel column on the right (Key
// stats, Real-time panel, event log), which scrolls on its own.
import { Flex } from "antd";
import type { Map as LeafletMap } from "leaflet";
import { useCallback, useEffect, useState } from "react";

import type { LiveEvent, Region, Stop } from "../../api/types";
import { MapView } from "../../components/MapView";
import { EmptyState } from "../../components/states/EmptyState";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { ConnectionBanner } from "../../live/ConnectionStatus";
import { LiveProvider } from "../../live/LiveProvider";
import { regionViewport } from "../../map/adapter";
import type { MapFocus } from "../../map/layers/FocusLayer";
import { MapLegend } from "../../map/MapLegend";
import { useRegion } from "../../region/regionContext";
import { DashboardToolbar } from "./DashboardToolbar";
import { EventHighlight, type EventHighlightTarget } from "./EventHighlight";
import { EventLogPanel } from "./EventLogPanel";
import { FollowVehicle } from "./FollowVehicle";
import { KeyStatsPanel } from "./KeyStatsPanel";
import { ALL_LAYERS, NO_HIDDEN_VEHICLES } from "./layers";
import { LiveMapLayers } from "./LiveMapLayers";
import { RealtimePanel } from "./RealtimePanel";

/** Header (64) + content padding (2 x 24) + page title (about 76). */
const SPACE_ABOVE_AND_BELOW = 188;
/** Zoom used when the map moves to a stop the user searched for (street level). */
const FIND_ZOOM = 17;
/** How long the searched stop stays marked. */
const FOCUS_MS = 6_000;
/** How long the vehicle and stop of a clicked event stay highlighted. */
const HIGHLIGHT_MS = 8_000;
/** Width of the panel column beside the map. */
const PANEL_WIDTH = 340; // room for longer texts in the Key stats tabs (NFR-I18N-10)

function Dashboard({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const [map, setMap] = useState<LeafletMap | null>(null);
  const [visible, setVisible] = useState(ALL_LAYERS);
  const [hiddenVehicleIds, setHiddenVehicleIds] = useState(NO_HIDDEN_VEHICLES);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const [trackedVehicleId, setTrackedVehicleId] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<EventHighlightTarget | null>(null);

  useEffect(() => {
    if (!focus) {
      return undefined;
    }
    const timer = window.setTimeout(() => setFocus(null), FOCUS_MS);
    return () => window.clearTimeout(timer);
  }, [focus]);

  useEffect(() => {
    if (!highlight) {
      return undefined;
    }
    const timer = window.setTimeout(() => setHighlight(null), HIGHLIGHT_MS);
    return () => window.clearTimeout(timer);
  }, [highlight]);

  const highlightEvent = useCallback((event: LiveEvent) => {
    setHighlight({
      eventId: event.id,
      vehicleId: event.vehicle_id ?? null,
      stopId: event.stop_id ?? null,
    });
  }, []);

  const findStop = useCallback(
    (stop: Stop) => {
      map?.setView([stop.lat, stop.lng], Math.max(map.getZoom(), FIND_ZOOM));
      setFocus({
        position: [stop.lat, stop.lng],
        label: localizedText(stop.name, i18n.language, region.default_locale),
      });
    },
    [map, i18n.language, region.default_locale],
  );

  const stopTracking = useCallback(() => setTrackedVehicleId(null), []);

  /** Track a vehicle (null: stop). A tracked vehicle is put back on the map if it was hidden. */
  const track = useCallback((vehicleId: string | null) => {
    setTrackedVehicleId(vehicleId);
    if (vehicleId) {
      setHiddenVehicleIds((hidden) =>
        hidden.has(vehicleId) ? new Set([...hidden].filter((id) => id !== vehicleId)) : hidden,
      );
    }
  }, []);

  /** Hiding the tracked vehicle in the toolbar also stops tracking it. */
  const hideVehicles = useCallback((hidden: ReadonlySet<string>) => {
    setHiddenVehicleIds(hidden);
    setTrackedVehicleId((tracked) => (tracked && hidden.has(tracked) ? null : tracked));
  }, []);

  return (
    <Flex
      vertical
      gap={12}
      style={{ height: `calc(100vh - ${SPACE_ABOVE_AND_BELOW}px)`, minHeight: 420 }}
    >
      <ConnectionBanner />
      <DashboardToolbar
        region={region}
        visible={visible}
        onVisibleChange={setVisible}
        hiddenVehicleIds={hiddenVehicleIds}
        onHiddenVehiclesChange={hideVehicles}
        onFindStop={findStop}
      />
      <Flex gap={12} style={{ flex: 1, minHeight: 0 }}>
        <div style={{ flex: 1, minWidth: 0, position: "relative" }}>
          <MapView
            viewport={regionViewport(region)}
            label={t("dashboard:map.label")}
            onMap={setMap}
          >
            <LiveMapLayers
              region={region}
              visible={visible}
              hiddenVehicleIds={hiddenVehicleIds}
              focus={focus}
            />
            {trackedVehicleId && (
              <FollowVehicle vehicleId={trackedVehicleId} onStop={stopTracking} />
            )}
            {highlight && (
              <EventHighlight
                target={highlight}
                region={region}
                keepView={trackedVehicleId !== null}
              />
            )}
          </MapView>
          <MapLegend />
        </div>
        <Flex vertical gap={12} style={{ width: PANEL_WIDTH, flexShrink: 0, overflowY: "auto" }}>
          <KeyStatsPanel region={region} />
          <RealtimePanel trackedVehicleId={trackedVehicleId} onTrack={track} />
          <EventLogPanel selectedEventId={highlight?.eventId ?? null} onSelect={highlightEvent} />
        </Flex>
      </Flex>
    </Flex>
  );
}

export function DashboardPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return (
    <LiveProvider regionId={region.id}>
      <Dashboard region={region} />
    </LiveProvider>
  );
}
