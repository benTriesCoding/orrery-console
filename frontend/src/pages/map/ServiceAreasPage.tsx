// Map > Service areas (FR-MAP-01/02): the region's service areas as a list with a filter for
// the kind and a search in name and description; columns No., region, name (the user's
// language, the others below), kind, description, polygon (Copy GeoJSON), show on map and
// registered. The map below the table draws the listed areas whose "show on map" is ticked,
// the same setting the live map follows.
//
// Administrators (map.edit, and a provider that can write areas) tick and untick "show on
// map" right in the table (saved at once) and edit an area, its polygon included, in its
// drawer; everyone else sees the boxes and the drawer read-only. Register draws a new area
// (map.create), Import GeoJSON adds and updates areas from a file (map.create and map.edit),
// Export GeoJSON saves the filtered list as a file (map.export) (FR-MAP-03).
import { CopyOutlined, PlusOutlined, UploadOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Checkbox, Flex, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { latLngBounds } from "leaflet";
import {
  type KeyboardEvent,
  type MouseEvent,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useMap } from "react-leaflet";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useMetaConfig, useServiceAreaList, useServiceAreaWrites } from "../../api/queries";
import type { AreaKind, Region, ServiceArea, ServiceAreaListQuery } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { MapView } from "../../components/MapView";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { errorText } from "../../components/list/fieldErrors";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { AreaMark } from "../../map/AreaMark";
import { areaPositions } from "../../map/derive";
import { ServiceAreasLayer } from "../../map/layers/ServiceAreasLayer";
import { useRegion } from "../../region/regionContext";
import { AreaDrawer } from "./AreaDrawer";
import { ImportAreasModal } from "./ImportAreasModal";
import { AREA_KINDS, areaFeature } from "./areaForm";

const LIST_OPTIONS: ListOptions = { filterKeys: ["kind"] };
const MAP_HEIGHT = 420;
/** Zoom no closer than this when the map fits the areas. */
const FIT_MAX_ZOOM = 15;

/** The drawer and the area it shows (kept while it closes); null = a new area. */
interface DrawerState {
  open: boolean;
  area: ServiceArea | null;
}

/** Fits the map to the shown areas whenever they change (and once the map has a size). */
function FitToAreas({ areas }: { areas: ServiceArea[] }) {
  const map = useMap();
  const key = areas.map((area) => area.id).join(",");
  useEffect(() => {
    const points = areas.flatMap((area) => areaPositions(area.geometry).flat(2));
    if (points.length === 0) {
      return undefined;
    }
    const bounds = latLngBounds(points);
    const fit = () => {
      if (map.getSize().x > 0) {
        map.fitBounds(bounds, { padding: [24, 24], maxZoom: FIT_MAX_ZOOM });
      }
    };
    fit();
    map.on("resize", fit);
    return () => {
      map.off("resize", fit);
    };
    // Once per set of areas (their IDs), not on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per set, see above
  }, [map, key]);
  return null;
}

/** The kinds' legend under the map. */
function AreasLegend() {
  const { t } = useT();
  return (
    <Flex
      role="group"
      aria-label={t("map:areas.legend")}
      wrap
      align="center"
      gap="4px 14px"
      style={{ fontSize: 12 }}
    >
      <Typography.Text strong style={{ fontSize: 12 }}>
        {t("map:areas.legend")}
      </Typography.Text>
      {AREA_KINDS.map((kind) => (
        <Flex key={kind} align="center" gap={6}>
          <AreaMark kind={kind} />
          {t(`map:areas.kind.${kind}`)}
        </Flex>
      ))}
    </Flex>
  );
}

/** Clicks and Enter inside a cell's own controls must not open the row. */
function keepInCell(event: MouseEvent | KeyboardEvent) {
  event.stopPropagation();
}

function ServiceAreas({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const { message } = AntApp.useApp();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as ServiceAreaListQuery;
  const areas = useServiceAreaList(region.id, query);
  const writes = useServiceAreaWrites(region.id);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, area: null });
  const [importing, setImporting] = useState(false);

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const writable = meta.data?.provider.capabilities.write_service_areas ?? false;
  const can = (permission: string) => user.permissions.includes(permission);
  const canEdit = writable && can("map.edit");
  const canCreate = writable && can("map.create");
  const listed = useMemo(() => areas.data?.items ?? [], [areas.data]);
  const shown = useMemo(() => listed.filter((area) => area.visible_on_map), [listed]);
  const name = useCallback(
    (area: ServiceArea) => localizedText(area.name, i18n.language, region.default_locale),
    [i18n.language, region.default_locale],
  );
  const pendingId = writes.update.isPending ? writes.update.variables?.id : undefined;

  const setVisible = (area: ServiceArea, visible: boolean) => {
    writes.update.mutate(
      { id: area.id, body: { visible_on_map: visible } },
      {
        onSuccess: () =>
          void message.success(
            t(visible ? "map:areas.shown" : "map:areas.hidden", { name: name(area) }),
          ),
        onError: (error) => void message.error(errorText(error, t)),
      },
    );
  };

  const copyGeoJson = async (area: ServiceArea) => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(areaFeature(area), null, 2));
      void message.success(t("map:areas.copied", { name: name(area) }));
    } catch {
      void message.error(t("map:areas.copyFailed"));
    }
  };

  const columns: ColumnsType<ServiceArea> = [
    {
      key: "region",
      title: t("map:areas.field.region"),
      render: () => localizedText(region.name, i18n.language, region.default_locale),
    },
    {
      key: "name",
      title: t("map:areas.field.name"),
      render: (_value, area) => {
        const own = name(area);
        const others = Object.values(area.name).filter((text) => text !== own);
        return (
          <div style={{ minWidth: 160 }}>
            <div>{own}</div>
            {others.length > 0 && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {others.join(" · ")}
              </Typography.Text>
            )}
          </div>
        );
      },
    },
    {
      key: "kind",
      title: t("map:areas.field.kind"),
      sorter: true,
      render: (_value, area) => (
        <Flex align="center" gap={6}>
          <AreaMark kind={area.kind} />
          {t(`map:areas.kind.${area.kind}`)}
        </Flex>
      ),
    },
    {
      key: "description",
      title: t("map:areas.field.description"),
      render: (_value, area) => (
        <Typography.Text
          style={{ maxWidth: 200 }}
          ellipsis={{ tooltip: area.description }}
          type={area.description ? undefined : "secondary"}
        >
          {area.description ?? EMPTY_VALUE}
        </Typography.Text>
      ),
    },
    {
      key: "polygon",
      title: t("map:areas.field.polygon"),
      render: (_value, area) => (
        <Button
          size="small"
          icon={<CopyOutlined />}
          aria-label={t("map:areas.copyFor", { name: name(area) })}
          onClick={(event) => {
            keepInCell(event);
            void copyGeoJson(area);
          }}
          onKeyDown={keepInCell}
        >
          {t("map:areas.copy")}
        </Button>
      ),
    },
    {
      key: "visible_on_map",
      title: t("map:areas.field.visible"),
      align: "center",
      render: (_value, area) => (
        <span onClick={keepInCell} onKeyDown={keepInCell}>
          <Checkbox
            checked={area.visible_on_map}
            disabled={!canEdit || pendingId === area.id}
            aria-label={t("map:areas.visibleFor", { name: name(area) })}
            onChange={(event) => setVisible(area, event.target.checked)}
          />
        </span>
      ),
    },
    {
      key: "created_at",
      title: t("map:areas.field.registered"),
      sorter: true,
      render: (_value, area) => formatDateTime(area.created_at, ctx, { style: "date" }),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/service-areas/export", {
        params: { query: { ...query, region_id: region.id } },
        parseAs: "blob",
      }),
    );

  // Keep the drawer's area up to date after a save or a tick in the table.
  const drawerArea = drawer.area
    ? (listed.find((area) => area.id === drawer.area?.id) ?? drawer.area)
    : null;

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          selects={[
            {
              name: "kind",
              label: t("map:areas.field.kind"),
              options: AREA_KINDS.map((kind: AreaKind) => ({
                value: kind,
                label: t(`map:areas.kind.${kind}`),
              })),
            },
          ]}
          searchFields={[
            { value: "name", label: t("map:areas.field.name") },
            { value: "description", label: t("map:areas.field.description") },
          ]}
        />
      }
      actions={
        <>
          {can("map.export") && (
            <ExportButton onExport={exportList} label={t("map:areas.exportGeoJson")} />
          )}
          {canCreate && canEdit && (
            <Button icon={<UploadOutlined />} onClick={() => setImporting(true)}>
              {t("map:areas.importGeoJson")}
            </Button>
          )}
          {canCreate && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setDrawer({ open: true, area: null })}
            >
              {t("map:areas.register")}
            </Button>
          )}
        </>
      }
      overlays={
        <>
          <AreaDrawer
            open={drawer.open}
            area={drawerArea}
            region={region}
            canEdit={drawerArea ? canEdit : canCreate}
            onClose={() => setDrawer((current) => ({ ...current, open: false }))}
          />
          <ImportAreasModal open={importing} region={region} onClose={() => setImporting(false)} />
        </>
      }
    >
      <Flex vertical gap={16}>
        <DataTable<ServiceArea>
          label={t("shell:page.serviceAreas")}
          query={areas}
          columns={columns}
          state={list.state}
          onPage={list.setPage}
          onSort={list.setSort}
          onRowClick={(area) => setDrawer({ open: true, area })}
          selectedId={drawer.open ? (drawerArea?.id ?? null) : null}
        />
        <Flex vertical gap={6}>
          <div style={{ height: MAP_HEIGHT }}>
            <MapView viewport={regionViewport(region)} label={t("map:areas.mapLabel")}>
              <FitToAreas areas={shown} />
              <ServiceAreasLayer
                areas={shown}
                label={name}
                highlightId={drawer.open ? (drawerArea?.id ?? null) : null}
              />
            </MapView>
          </div>
          <AreasLegend />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {t("map:areas.onMap", { shown: shown.length, count: listed.length })}
          </Typography.Text>
        </Flex>
      </Flex>
    </ListPage>
  );
}

export function ServiceAreasPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <ServiceAreas key={region.id} region={region} />;
}
