// Map > Stops (FR-MAP-05, 06, 08, 09): the region's stops as a list and a map side by side.
// Filters: call type, category, status and a search by stop ID or name (every language);
// columns: stop ID, call type, category, status and the name in the user's language (else the
// region's default) with the other languages below it. The map shows the stops of the list's
// current page with a legend; selecting a row moves the map to its stop, and clicking a
// marker selects its row. Export to Excel needs map.export (administrators).
//
// FR-MAP-07 (Phase 11.3): administrators (map.create, map.edit and a provider that can write
// stops) place a new stop with "Add stop" and a click on the map, move the selected stop by
// dragging its marker (confirmed in a dialog) and edit a stop in its drawer (Edit in its row);
// everyone else opens the same drawer read-only (View).
import { EditOutlined, EyeOutlined, PlusOutlined } from "@ant-design/icons";
import { Alert, App as AntApp, Button, Flex, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { latLngBounds, type Map as LeafletMap } from "leaflet";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMap, useMapEvents } from "react-leaflet";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import {
  useAllStops,
  useMetaConfig,
  useServiceAreas,
  useStops,
  useStopWrites,
} from "../../api/queries";
import type {
  Region,
  Stop,
  StopCallType,
  StopCategory,
  StopListQuery,
  StopStatus,
} from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { MapView } from "../../components/MapView";
import { DataTable } from "../../components/list/DataTable";
import { errorText } from "../../components/list/fieldErrors";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { type ChipTone, StatusChip } from "../../components/list/StatusChip";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { FocusLayer } from "../../map/layers/FocusLayer";
import { StopsLayer } from "../../map/layers/StopsLayer";
import { round } from "../../map/outline";
import { StopMark } from "../../map/StopMark";
import { STOP_KINDS } from "../../map/style";
import { useRegion } from "../../region/regionContext";
import { StopDrawer } from "./StopDrawer";
import { areaAt, newStopValues, type StopFormValues, suggestCode } from "./stopForm";

const LIST_OPTIONS: ListOptions = { filterKeys: ["call_type", "category", "status"] };
const CALL_TYPES: StopCallType[] = ["on_demand", "reservation", "both"];
const CATEGORIES: StopCategory[] = ["existing", "new", "temporary"];
const STATUSES: StopStatus[] = ["permanent", "temporary", "inactive"];
const STATUS_TONES: Record<StopStatus, ChipTone> = {
  permanent: "positive",
  temporary: "caution",
  inactive: "neutral",
};
/** Zoom used when the map moves to a selected stop (the streets around it). */
const STOP_ZOOM = 16;
/** The map fills the first screen below the filters and stays in view while the list scrolls,
 * just below the sticky header (56 px) and a gap. */
const MAP_HEIGHT = "max(400px, calc(100vh - 410px))";
const STICKY_TOP = 72;
/** Zoom no closer than this when the map fits the listed stops. */
const FIT_MAX_ZOOM = 16;

interface FitToStopsProps {
  stops: Stop[];
  /** True while a stop is selected: the map shows that stop and is not refitted. */
  hold: boolean;
}

/**
 * Fits the map to the listed stops whenever the list changes (filters, sort, page). Until the
 * user moves the map or selects a stop, it fits again when the map's box changes size (the
 * page's layout settling, a resized window); after that the map is theirs.
 */
function FitToStops({ stops, hold }: FitToStopsProps) {
  const map = useMap();
  const holdRef = useRef(hold);
  useEffect(() => {
    holdRef.current = hold;
  }, [hold]);
  const ids = stops.map((stop) => stop.id).join(",");

  useEffect(() => {
    if (stops.length === 0) {
      return undefined;
    }
    const bounds = latLngBounds(stops.map((stop): [number, number] => [stop.lat, stop.lng]));
    let touched = false;
    const fit = () => {
      // A map without a size (not laid out yet) cannot be fitted.
      if (!touched && !holdRef.current && map.getSize().x > 0) {
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: FIT_MAX_ZOOM });
      }
    };
    const touch = () => {
      touched = true;
    };
    const container = map.getContainer();
    fit();
    map.on("resize", fit);
    container.addEventListener("pointerdown", touch);
    container.addEventListener("wheel", touch, { passive: true });
    container.addEventListener("keydown", touch);
    return () => {
      map.off("resize", fit);
      container.removeEventListener("pointerdown", touch);
      container.removeEventListener("wheel", touch);
      container.removeEventListener("keydown", touch);
    };
    // Once per list (its stop IDs), not on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per list, see above
  }, [map, ids]);
  return null;
}

/** While placing a new stop: a click on the map says where (FR-MAP-07). */
function PlaceOnClick({ onPlace }: { onPlace: (position: { lat: number; lng: number }) => void }) {
  const map = useMap();
  useEffect(() => {
    const container = map.getContainer();
    container.style.cursor = "crosshair";
    return () => {
      container.style.cursor = "";
    };
  }, [map]);
  useMapEvents({ click: (event) => onPlace(event.latlng) });
  return null;
}

/** The drawer: a stop, or a new one with its starting values (kept while it closes). */
interface DrawerState {
  open: boolean;
  stop: Stop | null;
  newValues: StopFormValues | null;
}

/** The legend (FR-MAP-06) as one line under the map, so it never covers a stop. */
function StopsLegend() {
  const { t } = useT();
  return (
    <Flex
      role="group"
      aria-label={t("map:stops.legend")}
      wrap
      align="center"
      gap="4px 14px"
      style={{ fontSize: 12 }}
    >
      <Typography.Text strong style={{ fontSize: 12 }}>
        {t("map:stops.legend")}
      </Typography.Text>
      {STOP_KINDS.map((kind) => (
        <Flex key={kind} align="center" gap={6}>
          <StopMark kind={kind} />
          {kind === "inactive" ? t("map:stops.status.inactive") : t(`map:stops.callType.${kind}`)}
        </Flex>
      ))}
    </Flex>
  );
}

function Stops({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as StopListQuery;
  const stops = useStops(region.id, query);
  const [map, setMap] = useState<LeafletMap | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, stop: null, newValues: null });
  const allStops = useAllStops(region.id);
  const areas = useServiceAreas(region.id);
  const writes = useStopWrites(region.id);
  const writable = meta.data?.provider.capabilities.write_stops ?? false;
  const can = (permission: string) => user.permissions.includes(permission);
  const canEdit = writable && can("map.edit");
  const canCreate = writable && can("map.create");
  const usedCodes = useMemo(
    () => new Set((allStops.data ?? []).map((stop) => stop.code.toLowerCase())),
    [allStops.data],
  );

  const listed = useMemo(() => stops.data?.items ?? [], [stops.data]);
  // A selection belongs to the listed stops; another page or filter clears it.
  const selected = listed.find((stop) => stop.id === selectedId) ?? null;
  const name = useCallback(
    (stop: Stop) => localizedText(stop.name, i18n.language, region.default_locale),
    [i18n.language, region.default_locale],
  );

  const selectRow = (stop: Stop) => {
    setSelectedId(stop.id);
    map?.setView([stop.lat, stop.lng], Math.max(map.getZoom(), STOP_ZOOM));
  };
  const selectMarker = useCallback((stop: Stop) => {
    setSelectedId(stop.id);
    // Bring the row into view; the table may be scrolled away from it.
    document
      .querySelector(`tr[data-row-key="${CSS.escape(stop.id)}"]`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, []);

  const place = ({ lat, lng }: { lat: number; lng: number }) => {
    setPlacing(false);
    const position = { lat: round(lat), lng: round(lng) };
    const code = suggestCode((allStops.data ?? []).map((stop) => stop.code));
    const areaId = areaAt(areas.data ?? [], position);
    setDrawer({ open: true, stop: null, newValues: newStopValues(position, code, areaId) });
  };

  const move = (stop: Stop, position: { lat: number; lng: number }, putBack: () => void) => {
    modal.confirm({
      title: t("map:stops.moveTitle", { code: stop.code }),
      content: t("map:stops.moveText", { name: name(stop) }),
      okText: t("map:stops.moveOk"),
      cancelText: t("list:form.cancel"),
      onCancel: putBack,
      onOk: async () => {
        try {
          await writes.update.mutateAsync({ id: stop.id, body: position });
          void message.success(t("map:stops.moved", { code: stop.code }));
        } catch (error) {
          putBack();
          void message.error(errorText(error, t));
        }
      },
    });
  };

  const columns: ColumnsType<Stop> = [
    { key: "code", title: t("map:stops.field.code"), dataIndex: "code", sorter: true },
    {
      key: "open",
      title: t("map:stops.field.details"),
      width: 72,
      align: "center",
      render: (_value, stop) => (
        <Tooltip title={t(canEdit ? "map:stops.edit" : "map:stops.view")}>
          <Button
            size="small"
            icon={canEdit ? <EditOutlined /> : <EyeOutlined />}
            aria-label={t(canEdit ? "map:stops.editFor" : "map:stops.viewFor", {
              code: stop.code,
            })}
            onClick={(event) => {
              event.stopPropagation();
              setDrawer({ open: true, stop, newValues: null });
            }}
            onKeyDown={(event) => event.stopPropagation()}
          />
        </Tooltip>
      ),
    },
    {
      key: "call_type",
      title: t("map:stops.field.callType"),
      sorter: true,
      render: (_value, stop) => (
        <Flex align="center" gap={6} style={{ maxWidth: 140 }}>
          <StopMark kind={stop.call_type} />
          {t(`map:stops.callType.${stop.call_type}`)}
        </Flex>
      ),
    },
    {
      key: "category",
      title: t("map:stops.field.category"),
      render: (_value, stop) => t(`map:stops.category.${stop.category}`),
    },
    {
      key: "status",
      title: t("map:stops.field.status"),
      sorter: true,
      render: (_value, stop) => (
        <StatusChip tone={STATUS_TONES[stop.status]}>
          {t(`map:stops.status.${stop.status}`)}
        </StatusChip>
      ),
    },
    {
      key: "name",
      title: t("map:stops.field.name"),
      render: (_value, stop) => {
        const shown = name(stop);
        const others = Object.values(stop.name).filter((text) => text !== shown);
        return (
          <div style={{ minWidth: 160 }}>
            <div>{shown}</div>
            {others.length > 0 && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {others.join(" · ")}
              </Typography.Text>
            )}
          </div>
        );
      },
    },
  ];

  // Keep the drawer's stop up to date after a save or a move.
  const drawerStop = drawer.stop
    ? (listed.find((stop) => stop.id === drawer.stop?.id) ?? drawer.stop)
    : null;

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/stops/export", {
        params: { query: { ...query, region_id: region.id } },
        parseAs: "blob",
      }),
    );

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          selects={[
            {
              name: "call_type",
              label: t("map:stops.field.callType"),
              options: CALL_TYPES.map((value) => ({
                value,
                label: t(`map:stops.callType.${value}`),
              })),
              width: 220,
            },
            {
              name: "category",
              label: t("map:stops.field.category"),
              options: CATEGORIES.map((value) => ({
                value,
                label: t(`map:stops.category.${value}`),
              })),
            },
            {
              name: "status",
              label: t("map:stops.field.status"),
              options: STATUSES.map((value) => ({
                value,
                label: t(`map:stops.status.${value}`),
              })),
            },
          ]}
          searchFields={[
            { value: "code", label: t("map:stops.field.code") },
            { value: "name", label: t("map:stops.field.name") },
          ]}
        />
      }
      actions={
        <>
          {can("map.export") && <ExportButton onExport={exportList} />}
          {canCreate && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              disabled={placing}
              onClick={() => setPlacing(true)}
            >
              {t("map:stops.add")}
            </Button>
          )}
        </>
      }
      overlays={
        <StopDrawer
          open={drawer.open}
          stop={drawerStop}
          newValues={drawer.newValues}
          region={region}
          usedCodes={usedCodes}
          canEdit={drawerStop ? canEdit : canCreate}
          onCreated={(stop) => {
            setSelectedId(stop.id);
            setDrawer({ open: true, stop, newValues: null });
          }}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      {placing && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("map:stops.placeHint")}
          action={
            <Button size="small" onClick={() => setPlacing(false)}>
              {t("list:form.cancel")}
            </Button>
          }
        />
      )}
      {/* The list gets most of the width, so that all its columns, the names last, fit beside
          the map on a 1440 px screen (D-184); below about 900 px the map moves under it. */}
      <Flex gap={16} wrap align="flex-start">
        <div style={{ flex: "3 1 560px", minWidth: 0 }}>
          <DataTable<Stop>
            label={t("shell:page.stops")}
            query={stops}
            columns={columns}
            state={list.state}
            onPage={list.setPage}
            onSort={list.setSort}
            onRowClick={selectRow}
            selectedId={selected?.id ?? null}
          />
        </div>
        <Flex
          vertical
          gap={6}
          style={{ flex: "1 1 320px", minWidth: 0, position: "sticky", top: STICKY_TOP }}
        >
          <div style={{ height: MAP_HEIGHT }}>
            <MapView
              viewport={regionViewport(region)}
              label={t("map:stops.mapLabel")}
              onMap={setMap}
            >
              <FitToStops stops={listed} hold={selected !== null} />
              {placing && <PlaceOnClick onPlace={place} />}
              <StopsLayer
                stops={listed}
                locale={i18n.language}
                fallbackLocale={region.default_locale}
                onSelect={selectMarker}
                draggableId={canEdit ? (selected?.id ?? null) : null}
                onMove={canEdit ? move : undefined}
              />
              <FocusLayer
                focus={
                  selected
                    ? {
                        position: [selected.lat, selected.lng],
                        label: `${selected.code} · ${name(selected)}`,
                      }
                    : null
                }
              />
            </MapView>
          </div>
          <StopsLegend />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {t("map:stops.onMap", { count: listed.length })}
            {canEdit && ` ${t("map:stops.dragHint")}`}
          </Typography.Text>
        </Flex>
      </Flex>
    </ListPage>
  );
}

export function StopsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Stops key={region.id} region={region} />;
}
