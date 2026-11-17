// Operations > Trip history (list) (FR-OPS-10..14): the region's trips, one row per leg
// between two stops, with filters (operator, vehicle, period with presets, search by stop
// name, passenger ID or driver), newest first, today by default, and Excel export.
// Passenger IDs link to the passenger (FR-OPS-13) for users who may see passengers.
//
// Other pages link here with a vehicle chosen, e.g. /operations/history?vehicle_id=... from
// the live map's vehicle popup or the vehicle drawer. Each row's route icon opens the trip
// on Trip history (map).
import { NodeIndexOutlined } from "@ant-design/icons";
import { Flex, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo } from "react";
import { Link } from "react-router";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useAllStops, useOperators, useTrips, useVehicles } from "../../api/queries";
import type { Region, Trip, TripListQuery } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { todayRange } from "../../components/list/datePresets";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import {
  EMPTY_VALUE,
  formatContextFor,
  formatDateTime,
  formatDistance,
  formatLocalDate,
  toRegionDate,
} from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { passengerLink } from "../passengers/links";
import { replayLink } from "./replay";

const FILTER_KEYS = ["operator_id", "vehicle_id"];
/** Enough for every vehicle of a region in the vehicle filter (the API's largest page). */
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;

function PassengerIds({ ids, linked }: { ids: readonly string[]; linked: boolean }) {
  if (ids.length === 0) {
    return EMPTY_VALUE;
  }
  // FR-OPS-13: each ID opens the passenger, for users who may see passengers.
  return (
    <Flex gap={4} wrap>
      {ids.map((id) =>
        linked ? (
          <Link key={id} to={passengerLink(id)} onClick={(event) => event.stopPropagation()}>
            <Typography.Text code>{id}</Typography.Text>
          </Link>
        ) : (
          <Typography.Text key={id} code>
            {id}
          </Typography.Text>
        ),
      )}
    </Flex>
  );
}

function TripHistory({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const options = useMemo<ListOptions>(
    () => ({ filterKeys: FILTER_KEYS, defaultDates: () => todayRange(region.timezone) }),
    [region.timezone],
  );
  const list = useListState(options);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as TripListQuery;
  const trips = useTrips(region.id, query);
  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const stops = useAllStops(region.id);

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const stopLabel = (id: string) => {
    const stop = stops.data?.find((item) => item.id === id);
    return stop
      ? `${stop.code} · ${localizedText(stop.name, i18n.language, region.default_locale)}`
      : EMPTY_VALUE;
  };

  const operatorId = list.state.filters.operator_id;
  const vehicleOptions = (vehicles.data?.items ?? [])
    .filter((vehicle) => !operatorId || vehicle.operator_id === operatorId)
    .map((vehicle) => ({ value: vehicle.id, label: vehicle.display_name }));

  const columns: ColumnsType<Trip> = [
    {
      key: "vehicle",
      title: t("operations:trip.field.vehicle"),
      render: (_value, trip) => trip.vehicle_name ?? EMPTY_VALUE,
    },
    {
      key: "started_at",
      title: t("operations:trip.field.date"),
      sorter: true,
      render: (_value, trip) =>
        formatLocalDate(toRegionDate(trip.started_at, region.timezone), ctx),
    },
    {
      key: "operator",
      title: t("operations:trip.field.operator"),
      render: (_value, trip) => trip.operator_name ?? EMPTY_VALUE,
    },
    {
      key: "driver",
      title: t("operations:trip.field.driver"),
      render: (_value, trip) => trip.driver_name ?? EMPTY_VALUE,
    },
    {
      key: "time",
      title: t("operations:trip.field.time"),
      render: (_value, trip) =>
        `${formatDateTime(trip.started_at, ctx, { style: "time" })} – ${formatDateTime(
          trip.ended_at,
          ctx,
          { style: "time" },
        )}`,
    },
    {
      key: "distance_m",
      title: t("operations:trip.field.distance"),
      align: "right",
      sorter: true,
      render: (_value, trip) => formatDistance(trip.distance_m, ctx),
    },
    {
      key: "from",
      title: t("operations:trip.field.fromStop"),
      render: (_value, trip) => stopLabel(trip.from_stop_id),
    },
    {
      key: "to",
      title: t("operations:trip.field.toStop"),
      render: (_value, trip) => stopLabel(trip.to_stop_id),
    },
    {
      key: "route",
      title: t("operations:trip.field.route"),
      align: "center",
      // Opens Trip history (map) on this vehicle from the trip's start (FR-OPS-11).
      render: (_value, trip) => (
        <Tooltip title={t("operations:trip.routeOpen")}>
          <Link
            to={replayLink(trip, region.timezone)}
            aria-label={t("operations:trip.field.route")}
            style={{ display: "inline-flex", padding: 4, fontSize: 16 }}
          >
            <NodeIndexOutlined />
          </Link>
        </Tooltip>
      ),
    },
    {
      key: "passengers",
      title: t("operations:trip.field.passengers"),
      render: (_value, trip) => (
        <PassengerIds
          ids={trip.passenger_ids ?? []}
          linked={user.permissions.includes("passengers.view")}
        />
      ),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/trips/export", {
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
              name: "operator_id",
              label: t("operations:trip.field.operator"),
              options: (operators.data?.items ?? []).map((operator) => ({
                value: operator.id,
                label: operator.name,
              })),
              width: 200,
            },
            {
              name: "vehicle_id",
              label: t("operations:trip.field.vehicle"),
              options: vehicleOptions,
              width: 140,
            },
          ]}
          period={{ timeZone: region.timezone }}
          searchFields={[
            { value: "stop", label: t("operations:trip.search.stop") },
            { value: "passenger", label: t("operations:trip.search.passenger") },
            { value: "driver", label: t("operations:trip.search.driver") },
          ]}
        />
      }
      actions={
        user.permissions.includes("operations.export") ? (
          <ExportButton onExport={exportList} />
        ) : undefined
      }
    >
      <DataTable<Trip>
        label={t("shell:page.tripHistory")}
        query={trips}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
      />
    </ListPage>
  );
}

export function TripHistoryPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <TripHistory key={region.id} region={region} />;
}
